/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** The API's GraphQL URL for a deployed build; unset locally (the dev server proxies /graphql). */
  readonly VITE_API_URL?: string;
}
