import axios from "axios";
const KEY = "adminToken";
export const getToken = () => sessionStorage.getItem(KEY);
export const setToken = (t) => {
  t ? sessionStorage.setItem(KEY, t) : sessionStorage.removeItem(KEY);
  window.dispatchEvent(new Event("admin-auth-changed"));
};
const api = axios.create({ baseURL: "/api" });
api.interceptors.request.use((c) => { if (getToken()) c.headers.Authorization = `Bearer ${getToken()}`; return c; });
api.interceptors.response.use((r) => r.data, (e) => {
  if (e.response?.status === 401 && getToken()) setToken(null);
  const d = e.response?.data?.detail;
  throw new Error(typeof d === "string" ? d : e.response ? "Something in the form is not valid. Check it and try again." : "The server is not answering. Check that it is running.");
});
export const socketUrl = (path) => `${location.protocol === "https:" ? "wss" : "ws"}://${location.host}${path}`;
export default api;
