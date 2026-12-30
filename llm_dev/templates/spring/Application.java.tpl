package dev.llm.starter;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.Map;
import java.util.UUID;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.http.ResponseEntity;
import org.springframework.http.converter.HttpMessageNotReadableException;
import org.springframework.web.bind.annotation.*;

@SpringBootApplication
@RestController
public class Application {
    private static final Logger log = LoggerFactory.getLogger(Application.class);
    private final AnswerService service;
    private final String appKey;

    public Application(AnswerService service, @Value("${APP_API_KEY:}") String appKey) {
        this.service = service;
        this.appKey = appKey;
    }

    public static void main(String[] args) {
        SpringApplication.run(Application.class, args);
    }

    record Query(String question) {}
    record ApiResponse(boolean success, Object data, String error) {}

    @GetMapping("/health")
    ApiResponse health() {
        return new ApiResponse(true, Map.of("status", "ok"), null);
    }

    @ExceptionHandler(HttpMessageNotReadableException.class)
    ResponseEntity<ApiResponse> invalidBody() {
        return ResponseEntity.badRequest().body(new ApiResponse(false, null, "invalid_request"));
    }

    @PostMapping("/ask")
    ResponseEntity<ApiResponse> ask(@RequestBody Query body,
            @RequestHeader(value = "X-API-Key", defaultValue = "") String key) {
        long start = System.nanoTime();
        String traceId = UUID.randomUUID().toString();
        int status = 200;
        ApiResponse result;
        if (!appKey.isEmpty() && !MessageDigest.isEqual(appKey.getBytes(StandardCharsets.UTF_8),
                key.getBytes(StandardCharsets.UTF_8))) {
            status = 401;
            result = new ApiResponse(false, null, "unauthorized");
        } else if (body.question() == null || body.question().isBlank() || body.question().length() > 1000) {
            status = 422;
            result = new ApiResponse(false, null, "invalid_request");
        } else if (!service.withinRateLimit()) {
            status = 429;
            result = new ApiResponse(false, null, "rate_limited");
        } else {
            result = new ApiResponse(true, service.answer(body.question()), null);
        }
        log.atInfo().addKeyValue("trace_id", traceId)
            .addKeyValue("latency_ms", (System.nanoTime() - start) / 1_000_000)
            .addKeyValue("status", status).log("ask");
        return ResponseEntity.status(status).header("X-Trace-Id", traceId).body(result);
    }
}
