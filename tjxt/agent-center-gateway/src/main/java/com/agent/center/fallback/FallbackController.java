package com.agent.center.fallback;

import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;
import reactor.core.publisher.Mono;

import java.util.LinkedHashMap;
import java.util.Map;

@RestController
public class FallbackController {

    @RequestMapping("/fallback/ac")
    public Mono<ResponseEntity<Map<String, Object>>> agentCenterFallback() {
        Map<String, Object> body = new LinkedHashMap<>();
        body.put("code", 503);
        body.put("status", 503);
        body.put("message", "AgentCenter service is temporarily unavailable");
        return Mono.just(ResponseEntity.status(HttpStatus.SERVICE_UNAVAILABLE)
                .contentType(MediaType.APPLICATION_JSON)
                .body(body));
    }
}
