package com.agent.center.filter;

import cn.hutool.core.map.MapUtil;
import cn.hutool.core.util.ObjectUtil;
import com.agent.center.util.JwtUtils;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.cloud.gateway.filter.GatewayFilterChain;
import org.springframework.cloud.gateway.filter.GlobalFilter;
import org.springframework.core.Ordered;
import org.springframework.http.HttpMethod;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Component;
import org.springframework.web.server.ServerWebExchange;
import reactor.core.publisher.Mono;

import java.util.UUID;

@Component
public class AuthFilter implements GlobalFilter, Ordered {

    public static final String AUTHORIZATION_HEADER = "Authorization";
    public static final String GATEWAY_SECRET_HEADER = "X-Gateway-Secret";
    public static final String APP_ID_HEADER = "X-App-Id";
    public static final String APP_KEY_HEADER = "X-App-Key";
    public static final String REQUEST_ID_HEADER = "X-Request-Id";

    @Value("${jwt.public-key}")
    private String publicKey;

    @Value("${ac.gateway-secret:}")
    private String gatewaySecret;

    @Override
    public Mono<Void> filter(ServerWebExchange exchange, GatewayFilterChain chain) {
        var request = exchange.getRequest();
        var path = request.getPath().value();

        // 请求ID：保留调用方传入的，否则生成
        var incomingRequestId = request.getHeaders().getFirst(REQUEST_ID_HEADER);
        if (ObjectUtil.isEmpty(incomingRequestId)) {
            incomingRequestId = request.getHeaders().getFirst("requestId");
        }
        final String requestId = ObjectUtil.isEmpty(incomingRequestId) ? UUID.randomUUID().toString() : incomingRequestId;

        // 剥离客户端伪造的内部头
        exchange = exchange.mutate().request(b -> b.headers(h -> {
            h.remove("app_id");
            h.remove("app_key");
            h.remove("request-from");
            h.remove(GATEWAY_SECRET_HEADER);
            h.remove(APP_ID_HEADER);
            h.remove(APP_KEY_HEADER);
            h.remove(REQUEST_ID_HEADER);
            h.remove("requestId");
        })).build();

        boolean isPost = HttpMethod.POST.equals(request.getMethod());
        if ((isPost && ("/auth/token".equals(path) || "/acs/auth/token".equals(path)))
                || isHealth(path)) {
            return chain.filter(exchange);
        }

        var token = request.getHeaders().getFirst(AUTHORIZATION_HEADER);
        if (ObjectUtil.isEmpty(token)) {
            return unauthorized(exchange);
        }

        var bodyData = JwtUtils.checkToken(token, this.publicKey);
        if (ObjectUtil.isEmpty(bodyData)) {
            return unauthorized(exchange);
        }

        final String appId = MapUtil.getStr(bodyData, "app_id");
        final String appKey = MapUtil.getStr(bodyData, "app_key");
        final String secret = gatewaySecret == null ? "" : gatewaySecret;
        final String tk = token;

        ServerWebExchange newExchange = exchange.mutate()
                .request(builder -> builder.headers(h -> {
                    h.set(GATEWAY_SECRET_HEADER, secret);
                    h.set(APP_ID_HEADER, appId == null ? "" : appId);
                    h.set(APP_KEY_HEADER, appKey == null ? "" : appKey);
                    h.set(REQUEST_ID_HEADER, requestId);
                    // legacy headers read by the Python service
                    h.set("app_id", appId == null ? "" : appId);
                    h.set("app_key", appKey == null ? "" : appKey);
                    h.set("token", tk);
                    h.set("request-from", "agent-center-gateway");
                    // X-User-Id / X-User-Token are passed through untouched
                }))
                .build();

        return chain.filter(newExchange);
    }

    private static boolean isHealth(String path) {
        return path.startsWith("/actuator/health");
    }

    private static Mono<Void> unauthorized(ServerWebExchange exchange) {
        exchange.getResponse().setStatusCode(HttpStatus.UNAUTHORIZED);
        return exchange.getResponse().setComplete();
    }

    @Override
    public int getOrder() {
        // 认证需先于限流/熔断过滤器执行
        return -100;
    }
}
