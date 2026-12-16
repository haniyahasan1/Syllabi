// CloudFront viewer-request function for /api/* (cloudfront-js-2.0 runtime).
// Stamps the address CloudFront actually saw onto the request, for per-IP rate limits.
// Assigning (not appending) overwrites any x-viewer-ip the client sent, so it can't be
// forged; the API only trusts it because the request also carries CloudFront's origin secret.
function handler(event) {
  var request = event.request;
  request.headers['x-viewer-ip'] = { value: event.viewer.ip };
  return request;
}
