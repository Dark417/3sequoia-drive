export class ApiError extends Error {
  code?: string;
  constructor(message: string, code?: string) {
    super(message);
    this.code = code;
  }
}

export async function gql<T>(query: string, variables?: Record<string, unknown>): Promise<T> {
  const res = await fetch('/graphql', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ query, variables }),
  });
  if (!res.ok) throw new ApiError(`HTTP ${res.status}`);
  const body = await res.json();
  if (body.errors?.length) throw new ApiError(body.errors[0].message ?? 'GraphQL error', body.errors[0].extensions?.code);
  return body.data as T;
}
