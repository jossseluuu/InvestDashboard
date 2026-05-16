import axios from "axios";

const client = axios.create({
  baseURL: "/api",
  timeout: 15000,
  headers: { "Content-Type": "application/json" },
});

client.interceptors.response.use(
  (res) => res,
  (err) => {
    if (import.meta.env.DEV) {
      console.error("[API error]", err.response?.data ?? err.message);
    }
    return Promise.reject(err);
  }
);

export default client;
