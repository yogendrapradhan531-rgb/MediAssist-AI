import { useEffect, useState } from "react";
import { api } from "./api";

// The list lives on the server (backend/triage.py); fetched once and shared by every component.
let cached = null;
let inflight = null;

function fetchSpecialtiesOnce() {
  if (cached) return Promise.resolve(cached);
  if (!inflight) {
    inflight = api
      .specialties()
      .then((r) => {
        cached = r.specialties;
        return cached;
      })
      .finally(() => {
        inflight = null;
      });
  }
  return inflight;
}

export function useSpecialties() {
  const [list, setList] = useState(cached || []);
  useEffect(() => {
    if (cached) return;
    let active = true;
    fetchSpecialtiesOnce()
      .then((specialties) => {
        if (active) setList(specialties);
      })
      .catch(() => {
        if (active) setList([]);
      });
    return () => {
      active = false;
    };
  }, []);
  return list;
}
