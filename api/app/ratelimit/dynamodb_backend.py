"""DynamoDB backend (AWS Lambda): optimistic concurrency with conditional writes.

DynamoDB has no scripts, so each check reads the bucket, computes the result, and writes it
back only if nobody else wrote in between (checked with a version number). If someone did,
we re-read and retry. Each attempt is one GetItem plus at most one PutItem: O(1).
"""

import time
from collections.abc import Callable

from mypy_boto3_dynamodb import DynamoDBClient

from app.ratelimit.base import Decision, Rule, bucket_key, take_token

_MAX_ATTEMPTS = 10


class DynamoDBRateLimiter:
    def __init__(
        self, client: DynamoDBClient, table: str, clock: Callable[[], float] = time.time
    ) -> None:
        self._client = client
        self._table = table
        self._clock = clock

    def hit(self, rule: Rule, identifier: str) -> Decision:
        key = {"pk": {"S": bucket_key(rule, identifier)}}
        for _ in range(_MAX_ATTEMPTS):
            now_ms = int(self._clock() * 1000)
            item = self._client.get_item(TableName=self._table, Key=key, ConsistentRead=True).get(
                "Item"
            )
            if item:
                tokens = float(item["tokens"]["N"])
                last_ms = int(item["ts"]["N"])
                version = int(item["ver"]["N"])
            else:
                tokens, last_ms, version = float(rule.capacity), now_ms, 0

            tokens_left, decision = take_token(tokens, last_ms, now_ms, rule)
            if not decision.allowed:
                return decision  # denials don't change the bucket, so there's nothing to write

            try:
                self._client.put_item(
                    TableName=self._table,
                    Item={
                        **key,
                        "tokens": {"N": f"{tokens_left:.12f}"},
                        "ts": {"N": str(now_ms)},
                        # A version number, not the timestamp: two requests in the same
                        # millisecond would share a timestamp and could both pass the check.
                        "ver": {"N": str(version + 1)},
                        # TTL: DynamoDB deletes the item after the bucket would be full anyway.
                        "expires_at": {"N": str(now_ms // 1000 + rule.window_seconds + 60)},
                    },
                    ConditionExpression="attribute_not_exists(pk) OR ver = :ver",
                    ExpressionAttributeValues={":ver": {"N": str(version)}},
                )
                return decision
            except self._client.exceptions.ConditionalCheckFailedException:
                continue  # another request spent a token first: re-read and try again

        # Every failed attempt means another request succeeded, so the bucket is being
        # drained heavily. Deny (fail closed) rather than risk over-spending.
        return Decision(allowed=False, retry_after_seconds=1)
