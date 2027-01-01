// Internal one-read input for Compose's existing whole-route reuse.
// Not a new wire operation, store API, durable cache or receipt.
export const composeSnapshot=Symbol('janus.composeSnapshot')
