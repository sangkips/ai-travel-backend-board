import { useEffect, useState } from "react";

/** ``value`` once it has stopped changing for ``ms`` (e.g. a name while it's being typed). */
export function useDebounced<T>(value: T, ms: number): T {
  const [settled, setSettled] = useState(value);
  useEffect(() => {
    const timer = setTimeout(() => setSettled(value), ms);
    return () => clearTimeout(timer);
  }, [value, ms]);
  return settled;
}
