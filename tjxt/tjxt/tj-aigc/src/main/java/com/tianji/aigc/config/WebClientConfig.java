package com.tianji.aigc.config;

import com.tianji.common.constants.Constant;
import com.tianji.common.utils.TokenContext;
import com.tianji.common.utils.UserContext;
import feign.RequestInterceptor;
import io.netty.channel.ChannelOption;
import io.netty.handler.timeout.ReadTimeoutHandler;
import org.slf4j.MDC;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.cloud.client.loadbalancer.LoadBalanced;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.http.client.reactive.ReactorClientHttpConnector;
import org.springframework.util.StringUtils;
import org.springframework.web.reactive.function.client.WebClient;
import reactor.netty.http.client.HttpClient;
import reactor.netty.resources.ConnectionProvider;

import java.time.Duration;
import java.util.concurrent.TimeUnit;

@Configuration
public class WebClientConfig {

    @Bean
    @LoadBalanced
    public WebClient.Builder loadBalancedWebClientBuilder() {
        ConnectionProvider provider = ConnectionProvider.builder("aigc-webclient-pool")
                .maxConnections(200)
                .pendingAcquireTimeout(Duration.ofSeconds(5))
                .build();
        HttpClient httpClient = HttpClient.create(provider)
                .option(ChannelOption.CONNECT_TIMEOUT_MILLIS, 5000)
                .responseTimeout(Duration.ofSeconds(180))
                .doOnConnected(conn -> conn.addHandlerLast(new ReadTimeoutHandler(180, TimeUnit.SECONDS)));
        return WebClient.builder().clientConnector(new ReactorClientHttpConnector(httpClient));
    }

    @Bean
    public WebClient agentCenterWebClient(WebClient.Builder loadBalancedWebClientBuilder,
                                          @Value("${ac.gateway-url}") String gatewayUrl) {
        return loadBalancedWebClientBuilder.baseUrl(gatewayUrl).build();
    }

    /**
     * 向 agent-center-gateway Feign 请求透传可信用户身份、用户 Token 与全链路请求 ID
     */
    @Bean
    public RequestInterceptor agentCenterContextInterceptor() {
        return template -> {
            Long userId = UserContext.getUser();
            if (userId != null) {
                template.header("X-User-Id", userId.toString());
            }
            String userToken = TokenContext.getToken();
            if (StringUtils.hasText(userToken)) {
                template.header("X-User-Token", userToken);
            }
            String requestId = MDC.get(Constant.REQUEST_ID_HEADER);
            if (StringUtils.hasText(requestId)) {
                template.header("X-Request-Id", requestId);
            }
        };
    }
}
