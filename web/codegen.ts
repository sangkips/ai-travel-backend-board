import type { CodegenConfig } from "@graphql-codegen/cli";

// Types come from the API's committed schema (the contract; `make api-schema` updates it).
const config: CodegenConfig = {
  schema: "../api/schema.graphql",
  documents: ["src/**/*.{ts,tsx}", "!src/gql/**/*"],
  generates: {
    "src/gql/": {
      preset: "client",
      presetConfig: { fragmentMasking: false },
      config: { useTypeImports: true, enumsAsTypes: true },
    },
  },
  ignoreNoDocuments: true,
};

export default config;
