import type { CodegenConfig } from "@graphql-codegen/cli";

// Types come from the API's committed schema (the contract; `make api-schema` updates it).
const config: CodegenConfig = {
  schema: "../api/schema.graphql",
  documents: ["src/**/*.{ts,tsx}", "!src/gql/**/*"],
  generates: {
    "src/gql/": {
      preset: "client",
      presetConfig: { fragmentMasking: false },
      config: {
        useTypeImports: true,
        enumsAsTypes: true,
        // The API's custom scalars arrive as strings: ISO dates and times, and UUIDs.
        scalars: { Date: "string", DateTime: "string", UUID: "string" },
      },
    },
  },
  ignoreNoDocuments: true,
};

export default config;
