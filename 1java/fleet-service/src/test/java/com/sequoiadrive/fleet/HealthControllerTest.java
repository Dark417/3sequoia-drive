package com.sequoiadrive.fleet;

import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.content;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.test.web.servlet.MockMvc;

@SpringBootTest(properties = {FleetTestDb.URL, FleetTestDb.GRPC_PORT, FleetTestDb.SECRET})
@AutoConfigureMockMvc
class HealthControllerTest {
    @Autowired
    MockMvc mvc;

    @Test
    void healthzAnswersOk() throws Exception {
        mvc.perform(get("/healthz")).andExpect(status().isOk()).andExpect(content().json("{\"status\":\"ok\"}", true));
    }
}
