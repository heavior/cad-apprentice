// Words more than one part of the page says, kept in one place so they can't drift apart.

// While a comment has marks, the view can't move: the marks point at what's in it.
export const VIEW_LOCKED = 'Save or discard your marks to move the view';

// While a comment has marks, the parameters can't change: the marks point at the model as it is.
export const MEASURE_LOCKED = 'Save or discard your comment to measure';
export const MOVE_LOCKED = 'Save or discard your comment to move parts';
export const VALUES_LOCKED = 'Save or discard your marks to customize the model';

// Why a request failed, from its HTTP status, for when the server's answer says nothing itself.
export function httpWhy(status) {
  return { 403: "only this viewer's own pages may do that", 404: 'not found', 405: 'not allowed', 408: 'the upload stopped partway',
    413: 'too big to send', 415: 'the page sent the wrong kind of data' }[status] ?? `error ${status}`;
}
