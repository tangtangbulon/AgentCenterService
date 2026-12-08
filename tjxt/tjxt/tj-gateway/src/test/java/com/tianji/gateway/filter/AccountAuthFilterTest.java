package com.tianji.gateway.filter;

import com.tianji.authsdk.gateway.util.AuthUtil;
import com.tianji.common.domain.R;
import com.tianji.common.domain.dto.LoginUserDTO;
import com.tianji.gateway.config.AuthProperties;
import org.junit.jupiter.api.Test;
import org.mockito.Mockito;
import org.springframework.cloud.gateway.filter.GatewayFilterChain;
import org.springframework.mock.http.server.reactive.MockServerHttpRequest;
import org.springframework.mock.web.server.MockServerWebExchange;
import org.springframework.web.server.ServerWebExchange;
import reactor.core.publisher.Mono;

import java.util.Set;
import java.util.concurrent.atomic.AtomicReference;

import static com.tianji.auth.common.constants.JwtConstants.AUTHORIZATION_HEADER;
import static com.tianji.auth.common.constants.JwtConstants.TOKEN_HEADER;
import static com.tianji.auth.common.constants.JwtConstants.USER_HEADER;
import static org.junit.jupiter.api.Assertions.*;

class AccountAuthFilterTest {

    @Test
    void stripsSpoofedUserInfoOnExcludedAndUnauthenticatedPaths() {
        AuthUtil authUtil = Mockito.mock(AuthUtil.class);
        AuthProperties props = new AuthProperties();
        props.setExcludePath(Set.of("GET:/public/**"));
        AccountAuthFilter filter = new AccountAuthFilter(authUtil, props);

        AtomicReference<ServerWebExchange> captured = new AtomicReference<>();
        GatewayFilterChain chain = ex -> {
            captured.set(ex);
            return Mono.empty();
        };

        var excludedReq = MockServerHttpRequest.get("/public/ping")
                .header(USER_HEADER, "2")
                .header(TOKEN_HEADER, "forged-token")
                .build();
        filter.filter(MockServerWebExchange.from(excludedReq), chain).block();
        assertNull(captured.get().getRequest().getHeaders().getFirst(USER_HEADER));
        assertNull(captured.get().getRequest().getHeaders().getFirst(TOKEN_HEADER));

        Mockito.when(authUtil.parseToken("")).thenReturn(R.error(401, "invalid"));
        var unauthReq = MockServerHttpRequest.get("/ais/session/history")
                .header(USER_HEADER, "2")
                .header(TOKEN_HEADER, "forged-token")
                .build();
        filter.filter(MockServerWebExchange.from(unauthReq), chain).block();
        assertNull(captured.get().getRequest().getHeaders().getFirst(USER_HEADER));
        assertNull(captured.get().getRequest().getHeaders().getFirst(TOKEN_HEADER));
    }

    @Test
    void setsVerifiedUserInfoWhenTokenValid() {
        AuthUtil authUtil = Mockito.mock(AuthUtil.class);
        AuthProperties props = new AuthProperties();
        props.setExcludePath(Set.of());
        AccountAuthFilter filter = new AccountAuthFilter(authUtil, props);

        LoginUserDTO dto = new LoginUserDTO();
        dto.setUserId(42L);
        Mockito.when(authUtil.parseToken("valid-jwt")).thenReturn(R.ok(dto));

        AtomicReference<ServerWebExchange> captured = new AtomicReference<>();
        GatewayFilterChain chain = ex -> {
            captured.set(ex);
            return Mono.empty();
        };

        var req = MockServerHttpRequest.get("/ais/chat")
                .header(AUTHORIZATION_HEADER, "valid-jwt")
                .header(USER_HEADER, "999")
                .build();
        filter.filter(MockServerWebExchange.from(req), chain).block();
        assertEquals("42", captured.get().getRequest().getHeaders().getFirst(USER_HEADER));
        assertEquals("valid-jwt", captured.get().getRequest().getHeaders().getFirst(TOKEN_HEADER));
    }
}
