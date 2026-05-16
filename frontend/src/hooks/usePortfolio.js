import { useState, useEffect, useCallback } from "react";
import client from "../api/client";

export function usePortfolio() {
  const [assets, setAssets] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const fetchAssets = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await client.get("/portfolio");
      setAssets(res.data.data ?? []);
    } catch (err) {
      setError(err.response?.data?.error ?? "Failed to load portfolio");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchAssets();
  }, [fetchAssets]);

  const addAsset = useCallback(async (payload) => {
    const res = await client.post("/portfolio", payload);
    await fetchAssets();
    return res.data.data;
  }, [fetchAssets]);

  const updateAsset = useCallback(async (id, payload) => {
    const res = await client.put(`/portfolio/${id}`, payload);
    await fetchAssets();
    return res.data.data;
  }, [fetchAssets]);

  const removeAsset = useCallback(async (id) => {
    await client.delete(`/portfolio/${id}`);
    setAssets((prev) => prev.filter((a) => a.id !== id));
  }, []);

  return { assets, loading, error, refetch: fetchAssets, addAsset, updateAsset, removeAsset };
}
