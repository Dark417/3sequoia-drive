package com.sequoiadrive.gateway;

import static org.junit.jupiter.api.Assertions.assertEquals;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import org.junit.jupiter.api.Test;

/** `TokenCheck` exists in `common` and here (the gateway does not depend on `common`); the two must not drift. */
class TokenCheckCopyTest {
    @Test
    void theCopyMatchesCommon() throws IOException {
        Path here = Path.of("src/main/java/com/sequoiadrive/gateway/TokenCheck.java");
        Path common = Path.of("../common/src/main/java/com/sequoiadrive/common/TokenCheck.java");
        assertEquals(code(Files.readString(common)), code(Files.readString(here)));
    }

    private static String code(String source) {
        return source.substring(source.indexOf("\nimport ")).replaceAll("\\s+", " ");
    }
}
