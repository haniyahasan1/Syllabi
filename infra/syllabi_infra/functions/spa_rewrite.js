// CloudFront viewer-request function for the web app (cloudfront-js-2.0 runtime).
// The React app handles routes like /calendar or /documents/123 itself, but S3 only has
// index.html and the built assets. Any path without a file extension gets index.html;
// real files (/assets/index-abc.js, /favicon.svg) pass through untouched. O(1) per request.
function handler(event) {
  var request = event.request;
  var last = request.uri.split('/').pop();
  if (last.indexOf('.') === -1) {
    request.uri = '/index.html';
  }
  return request;
}
