// A mutation operation may have at most 5 root fields (contracts/README.md "Gateway Rules", playtest 261211-0208 N2).
// Plain .mjs with JSDoc, so `node --test` runs it without a TypeScript step.
import { GraphQLError, Kind } from 'graphql';

export const MAX_MUTATION_FIELDS = 5;

/**
 * Counts the root fields of each mutation operation, through fragment spreads and inline fragments;
 * a fragment spread twice counts twice. Stops counting once over the limit.
 * @param {import('graphql').ValidationContext} context
 * @returns {import('graphql').ASTVisitor}
 */
export function maxMutationFields(context) {
  return {
    OperationDefinition(operation) {
      if (operation.operation !== 'mutation') return;
      let count = 0;
      const expanding = new Set(); // fragment cycles are reported by another rule; do not loop on them here
      /** @param {import('graphql').SelectionSetNode} set */
      const walk = (set) => {
        for (const selection of set.selections) {
          if (count > MAX_MUTATION_FIELDS) return;
          if (selection.kind === Kind.FIELD) {
            count += 1;
          } else if (selection.kind === Kind.INLINE_FRAGMENT) {
            walk(selection.selectionSet);
          } else {
            const name = selection.name.value;
            const fragment = context.getFragment(name);
            if (!fragment || expanding.has(name)) continue;
            expanding.add(name);
            walk(fragment.selectionSet);
            expanding.delete(name);
          }
        }
      };
      walk(operation.selectionSet);
      if (count > MAX_MUTATION_FIELDS) {
        context.reportError(new GraphQLError(`A request may contain at most ${MAX_MUTATION_FIELDS} mutations.`, {
          nodes: operation,
          extensions: { code: 'TOO_MANY_MUTATIONS' },
        }));
      }
    },
  };
}
