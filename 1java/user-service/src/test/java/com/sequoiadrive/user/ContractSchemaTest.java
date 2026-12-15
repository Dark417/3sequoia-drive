package com.sequoiadrive.user;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.netflix.graphql.dgs.DgsQueryExecutor;
import com.sequoiadrive.common.SdlShape;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Set;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;

/** The served `_service { sdl }` has the types, fields, arguments and nullability of contracts/graphql/user.graphqls. */
@SpringBootTest(properties = {UserTestProps.DB, UserTestProps.SECRET, UserTestProps.GRPC_PORT})
class ContractSchemaTest {
    @Autowired
    DgsQueryExecutor graphql;

    @Test
    void servedSdlMatchesTheContract() throws Exception {
        String contract = Files.readString(Path.of("../../contracts/graphql/user.graphqls"), StandardCharsets.UTF_8);
        String served = graphql.executeAndExtractJsonPath("{ _service { sdl } }", "data._service.sdl");
        Set<String> expected = SdlShape.of(contract);
        assertTrue(expected.size() > 5, expected.toString());
        assertEquals(String.join("\n", expected), String.join("\n", SdlShape.of(served)));
    }
}
