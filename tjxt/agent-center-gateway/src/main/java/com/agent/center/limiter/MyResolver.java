package com.agent.center.limiter;

import org.springframework.cloud.gateway.filter.ratelimit.KeyResolver;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import reactor.core.publisher.Mono;

@Configuration
public class MyResolver {

    @Bean
    public KeyResolver apiKeyResolver() {
        return exchange -> {
            var headers = exchange.getRequest().getHeaders();
            var appId = headers.getFirst("X-App-Id");
            var userId = headers.getFirst("X-User-Id");
            var path = exchange.getRequest().getPath().value();
            return Mono.just((appId == null ? "-" : appId) + ":" + (userId == null ? "-" : userId) + ":" + path);
        };
    }

}
