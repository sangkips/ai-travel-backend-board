const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

/** Whether ``id`` could be a Place's id: the API rejects anything else with a raw parse error. */
export function isPlaceId(id: string | null | undefined): id is string {
  return Boolean(id && UUID.test(id));
}
