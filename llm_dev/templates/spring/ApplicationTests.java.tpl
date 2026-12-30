package dev.llm.starter;

import static org.junit.jupiter.api.Assertions.*;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.http.MediaType;
import org.springframework.test.web.servlet.MockMvc;

@SpringBootTest(properties = "APP_API_KEY=demo")
@AutoConfigureMockMvc
class ApplicationTests {
    @Autowired MockMvc mvc;

    @Test
    void requiresAuthorizationAndReturnsEvidence() throws Exception {
        var body = "{\"question\":\"대출 한도\"}";
        mvc.perform(post("/ask").contentType(MediaType.APPLICATION_JSON).content(body))
            .andExpect(status().isUnauthorized()).andExpect(jsonPath("$.success").value(false));
        mvc.perform(post("/ask").header("X-API-Key", "demo")
                .contentType(MediaType.APPLICATION_JSON).content(body))
            .andExpect(status().isOk()).andExpect(header().exists("X-Trace-Id"))
            .andExpect(jsonPath("$.data.sources[0]").value("loans"));
    }

    @Test
    void masksPiiAndAbstainsWithoutEvidence() {
        var service = new AnswerService();
        assertEquals("[가림]", service.maskPii("sample@example.org"));
        assertTrue(service.answer("주차 요금").sources().isEmpty());
        for (int i = 0; i < 60; i++) assertTrue(service.withinRateLimit());
        assertFalse(service.withinRateLimit());
    }
}
