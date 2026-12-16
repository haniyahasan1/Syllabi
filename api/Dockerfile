# One image for every Syllabi Lambda. Each function picks its entry point with CMD:
#   app.lambda_api.handler                (API, default)
#   app.ingestion.lambda_handler.handler  (ingestion + extraction worker)
#   app.migrate_handler.handler           (database migrations, run on deploy)
#
# Built for arm64 (AWS Graviton): about 20% cheaper per second than x86 on Lambda.
FROM public.ecr.aws/lambda/python:3.12

# uv only installs the locked dependencies; it isn't needed at run time.
COPY --from=ghcr.io/astral-sh/uv:0.13.15 /uv /bin/uv

# Dependencies first, in their own layer: code changes don't reinstall them.
# The lockfile pins exact versions, so the image matches what the tests ran against.
COPY pyproject.toml uv.lock /tmp/build/
RUN cd /tmp/build \
    && uv export --frozen --no-dev --no-emit-project --no-hashes -o requirements.txt \
    && uv pip install --system --no-cache --target "${LAMBDA_TASK_ROOT}" -r requirements.txt \
    && rm -rf /tmp/build

COPY alembic.ini ${LAMBDA_TASK_ROOT}/
COPY migrations ${LAMBDA_TASK_ROOT}/migrations
COPY app ${LAMBDA_TASK_ROOT}/app

CMD ["app.lambda_api.handler"]
