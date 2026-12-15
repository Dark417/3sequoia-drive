"""Federation schema that logs business errors as one INFO line and keeps tracebacks for unexpected ones."""

import logging

from graphql import GraphQLError
from strawberry.federation import Schema as _FederationSchema

log = logging.getLogger("sequoia.graphql")


def business_error(code: str, message: str, **extensions) -> GraphQLError:
    return GraphQLError(message, extensions={"code": code, **extensions})


class Schema(_FederationSchema):
    def process_errors(self, errors, execution_context=None) -> None:
        unexpected = []
        for error in errors:
            code = (error.extensions or {}).get("code")
            if code and (error.original_error is None or isinstance(error.original_error, GraphQLError)):
                where = ".".join(str(p) for p in (error.path or [])[:1]) or (
                    getattr(execution_context, "operation_name", None) or "?"
                )
                log.info("business error %s on %s", code, where)
            else:
                unexpected.append(error)
        if unexpected:
            super().process_errors(unexpected, execution_context)
