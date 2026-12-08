package com.tianji.aigc.service.impl;

import cn.hutool.core.util.StrUtil;
import cn.hutool.json.JSONUtil;
import com.tianji.aigc.constant.Constant;
import com.tianji.aigc.service.AuthService;
import com.tianji.aigc.service.ChatService;
import com.tianji.aigc.vo.ChatEventVO;
import com.tianji.api.client.ac.AgentCenterClient;
import com.tianji.common.utils.TokenContext;
import com.tianji.common.utils.UserContext;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.slf4j.MDC;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.MediaType;
import org.springframework.stereotype.Service;
import org.springframework.web.reactive.function.client.WebClient;
import reactor.core.publisher.Flux;

import java.time.Duration;
import java.util.Map;
import java.util.Objects;

import static com.tianji.api.client.ac.AgentCenterClient.AUTHORIZATION_HEADER;

@Slf4j
@Service
@RequiredArgsConstructor
public class ChatServiceImpl implements ChatService {

    private final WebClient agentCenterWebClient;
    private final AuthService authService;
    private final AgentCenterClient agentCenterClient;

    @Value("${ac.default-agent-id:1001}")
    private Long defaultAgentId;

    @Override
    public Flux<ChatEventVO> chat(String question, String sessionId) {
        return this.doChat(question, sessionId, defaultAgentId);
    }

    private Flux<ChatEventVO> doChat(String question, String sessionId, Long agentId) {
        var requestBody = Map.of(
                "question", Objects.requireNonNullElse(question, ""),
                "sessionId", Objects.requireNonNullElse(sessionId, ""),
                "userToken", Objects.requireNonNullElse(TokenContext.getToken(), ""),
                "agentId", agentId
        );

        Long userId = UserContext.getUser();
        String userToken = Objects.requireNonNullElse(TokenContext.getToken(), "");
        String requestId = Objects.requireNonNullElse(MDC.get(com.tianji.common.constants.Constant.REQUEST_ID_HEADER), "");

        return agentCenterWebClient
                .post()
                .uri("/acs/chat")
                .contentType(MediaType.APPLICATION_JSON)
                .accept(MediaType.TEXT_EVENT_STREAM)
                .bodyValue(requestBody)
                .header(AUTHORIZATION_HEADER, authService.getToken())
                .header("X-User-Id", userId == null ? "" : userId.toString())
                .header("X-User-Token", userToken)
                .header("X-Request-Id", requestId)
                .retrieve()
                .bodyToFlux(String.class)
                .filter(StrUtil::isNotBlank)
                .mapNotNull(event -> {
                    try {
                        return JSONUtil.toBean(event, ChatEventVO.class);
                    } catch (Exception e) {
                        log.warn("Failed to parse SSE event payload: {}", e.getMessage());
                        return null;
                    }
                })
                .onErrorResume(err -> {
                    log.error("AgentCenter SSE stream failed for sessionId={}: {}", sessionId, err.getMessage());
                    return Flux.just(
                            ChatEventVO.builder().eventType(2001).eventData("AI 服务暂时不可用，请稍后再试").build(),
                            ChatEventVO.builder().eventType(1002).eventData(null).build()
                    );
                });
    }

    @Override
    public void stop(String sessionId) {
        this.agentCenterClient.stop(defaultAgentId, sessionId, this.authService.getToken());
    }

    @Override
    public String chatText(String question) {
        var token = this.authService.getToken();
        var session = this.agentCenterClient.createSession(1, Constant.TEXT_AGENT_ID, UserContext.getUser(), token);
        var answer = new StringBuilder();
        this.doChat(question, session.getSessionId(), Constant.TEXT_AGENT_ID)
                .doOnNext(event -> {
                    if (event.getEventType() == 1001 && event.getEventData() != null) {
                        answer.append(event.getEventData());
                    }
                })
                .blockLast(Duration.ofSeconds(60));
        return answer.toString();
    }
}
