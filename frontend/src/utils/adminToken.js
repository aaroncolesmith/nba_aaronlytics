import axios from 'axios';

// The backend requires an admin token (X-Admin-Token) to change AI settings, and skips the AI
// rate limits for requests that carry it. The token is asked for once and kept in localStorage.
const STORAGE_KEY = 'aaronlytics_admin_token';

export const adminHeaders = () => {
    const token = localStorage.getItem(STORAGE_KEY);
    return token ? { 'X-Admin-Token': token } : {};
};

// POST /api/ai/settings, asking for the admin token if the server wants one.
export const saveAiSettings = async (payload) => {
    try {
        return await axios.post('/api/ai/settings', payload, { headers: adminHeaders() });
    } catch (err) {
        if (err.response?.status !== 401) throw err;
        const token = window.prompt('Admin token required to change AI settings:');
        if (!token) throw err;
        localStorage.setItem(STORAGE_KEY, token.trim());
        try {
            return await axios.post('/api/ai/settings', payload, { headers: adminHeaders() });
        } catch (retryErr) {
            if (retryErr.response?.status === 401) localStorage.removeItem(STORAGE_KEY);
            throw retryErr;
        }
    }
};
