package com.sequoiadrive.common;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNotEquals;

import org.junit.jupiter.api.Test;

/** The contract tests of the subgraphs rely on SdlShape seeing every difference that matters, and only those. */
class SdlShapeTest {
    static final String BASE = "type Query { a(x: Int, y: ID!): String! }\ntype T @key(fields: \"id\") { id: ID! }";

    @Test
    void orderWhitespaceAndKeyDefaultsDoNotMatter() {
        assertEquals(SdlShape.of(BASE), SdlShape.of(
                "type T @key(fields : \"id\", resolvable : true) {\n  id: ID!\n}\n\ntype Query {\n  a(y: ID!, x: Int): String!\n"
                        + "  _service: _Service!\n}\ntype _Service { sdl: String! }\nenum ErrorType { X }"));
    }

    @Test
    void nullabilityArgumentsFieldsAndKeysMatter() {
        assertNotEquals(SdlShape.of(BASE), SdlShape.of(BASE.replace("String!", "String")));
        assertNotEquals(SdlShape.of(BASE), SdlShape.of(BASE.replace("x: Int", "x: Int!")));
        assertNotEquals(SdlShape.of(BASE), SdlShape.of(BASE.replace("x: Int, ", "")));
        assertNotEquals(SdlShape.of(BASE), SdlShape.of(BASE.replace("id: ID! }", "id: ID! b: Int }")));
        assertNotEquals(SdlShape.of(BASE), SdlShape.of(BASE.replace("@key(fields: \"id\")", "@key(fields: \"id\", resolvable: false)")));
        assertNotEquals(SdlShape.of(BASE), SdlShape.of(BASE + "\nenum E { A }"));
    }
}
