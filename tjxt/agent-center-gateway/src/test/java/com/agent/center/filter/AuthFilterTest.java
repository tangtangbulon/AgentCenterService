package com.agent.center.filter;

import com.agent.center.fallback.FallbackController;
import io.jsonwebtoken.Jwts;
import io.jsonwebtoken.SignatureAlgorithm;
import org.junit.jupiter.api.Test;
import org.springframework.cloud.gateway.filter.GatewayFilterChain;
import org.springframework.http.HttpStatus;
import org.springframework.mock.http.server.reactive.MockServerHttpRequest;
import org.springframework.mock.web.server.MockServerWebExchange;
import org.springframework.test.util.ReflectionTestUtils;
import org.springframework.web.server.ServerWebExchange;
import reactor.core.publisher.Mono;

import java.security.KeyPair;
import java.security.KeyPairGenerator;
import java.util.Base64;
import java.util.Date;
import java.util.concurrent.atomic.AtomicReference;

import static org.junit.jupiter.api.Assertions.*;

class AuthFilterTest {

    @Test
    void enforcesAuthStripsSpoofedHeadersAndInjectsGatewayHeaders() throws Exception {
        KeyPairGenerator kpg = KeyPairGenerator.getInstance("RSA");
        kpg.initialize(2048);
        KeyPair kp = kpg.generateKeyPair();
        String pubB64 = Base64.getEncoder().encodeToString(kp.getPublic().getEncoded());

        AuthFilter filter = new AuthFilter();
        ReflectionTestUtils.setField(filter, "publicKey", pubB64);
        ReflectionTestUtils.setField(filter, "gatewaySecret", "gw-sec");

        assertTrue(filter.getOrder() < 0);

        AtomicReference<ServerWebExchange> forwarded = new AtomicReference<>();
        GatewayFilterChain chain = ex -> {
            forwarded.set(ex);
            return Mono.empty();
        };

        // 1. Missing token -> 401
        var noAuth = MockServerWebExchange.from(MockServerHttpRequest.get("/session/history").build());
        filter.filter(noAuth, chain).block();
        assertEquals(HttpStatus.UNAUTHORIZED, noAuth.getResponse().getStatusCode());

        // 2. POST /auth/token allowed without JWT, spoofed gateway headers stripped
        var authExchange = MockServerWebExchange.from(
                MockServerHttpRequest.post("/auth/token")
                        .header("X-Gateway-Secret", "evil")
                        .header("app_id", "999")
                        .build()
        );
        filter.filter(authExchange, chain).block();
        assertNull(forwarded.get().getRequest().getHeaders().getFirst("X-Gateway-Secret"));
        assertNull(forwarded.get().getRequest().getHeaders().getFirst("app_id"));

        // 3. Valid RSA-2048 JWT -> injects gateway secret, app info, request id, preserves user headers
        String jwt = Jwts.builder()
                .claim("app_id", "10")
                .claim("app_key", "k10")
                .setExpiration(new Date(System.currentTimeMillis() + 60_000))
                .signWith(SignatureAlgorithm.RS256, kp.getPrivate())
                .compact();

        var validExchange = MockServerHttpRequest.post("/chat")
                .header(AuthFilter.AUTHORIZATION_HEADER, jwt)
                .header("X-Gateway-Secret", "evil")
                .header("X-User-Id", "77")
                .header("X-User-Token", "ut-77")
                .build();
        filter.filter(MockServerWebExchange.from(validExchange), chain).block();
        var hdrs = forwarded.get().getRequest().getHeaders();
        assertEquals("gw-sec", hdrs.getFirst(AuthFilter.GATEWAY_SECRET_HEADER));
        assertEquals("10", hdrs.getFirst(AuthFilter.APP_ID_HEADER));
        assertEquals("k10", hdrs.getFirst(AuthFilter.APP_KEY_HEADER));
        assertEquals("77", hdrs.getFirst("X-User-Id"));
        assertEquals("ut-77", hdrs.getFirst("X-User-Token"));
        assertNotNull(hdrs.getFirst(AuthFilter.REQUEST_ID_HEADER));
    }

    @Test
    void fallbackReturns503Json() {
        var controller = new FallbackController();
        var resp = controller.agentCenterFallback().block();
        assertNotNull(resp);
        assertEquals(HttpStatus.SERVICE_UNAVAILABLE, resp.getStatusCode());
        assertEquals(503, resp.getBody().get("code"));
    }
}
