// Turn an axios error into a sentence to show the user. FastAPI puts a string in
// `detail` for HTTPException, and a list of field errors for request validation (422).
export function apiErrorMessage(err, fallback = 'Something went wrong. Please try again.') {
    const res = err?.response;
    if (!res) return "Couldn't reach the server. Check your connection and try again.";
    const detail = res.data?.detail;
    if (typeof detail === 'string' && detail) return detail;
    if (Array.isArray(detail) && detail.length) {
        return detail
            .map(d => {
                const field = (d.loc || []).filter(p => p !== 'query' && p !== 'body').join('.');
                return field ? `${field}: ${d.msg}` : d.msg;
            })
            .join('; ');
    }
    if (res.status === 429) return 'Too many requests. Please wait a minute and try again.';
    if (res.status >= 500) return 'The server hit an error. Please try again.';
    return fallback;
}
