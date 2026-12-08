package com.tianji.aigc.service.impl;

import cn.hutool.core.bean.BeanUtil;
import cn.hutool.core.collection.CollStreamUtil;
import cn.hutool.core.map.MapUtil;
import com.tianji.aigc.enums.MessageTypeEnum;
import com.tianji.aigc.service.AuthService;
import com.tianji.aigc.service.ChatSessionService;
import com.tianji.aigc.vo.ChatSessionVO;
import com.tianji.aigc.vo.MessageVO;
import com.tianji.aigc.vo.SessionVO;
import com.tianji.api.client.ac.AgentCenterClient;
import com.tianji.common.utils.UserContext;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;

import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

@Slf4j
@Service
@RequiredArgsConstructor
public class ChatSessionServiceImpl implements ChatSessionService {

    private final AgentCenterClient agentCenterClient;
    private final AuthService authService;

    @Value("${ac.default-agent-id:1001}")
    private Long defaultAgentId;

    @Override
    public SessionVO createSession(Integer num) {
        var token = this.authService.getToken();
        var userId = UserContext.getUser();
        var sessionDTO = this.agentCenterClient.createSession(num, defaultAgentId, userId, token);
        return BeanUtil.toBean(sessionDTO, SessionVO.class);
    }

    @Override
    public List<SessionVO.Example> hotExamples(Integer num) {
        var token = this.authService.getToken();
        var hotExamples = this.agentCenterClient.hotExamples(num, defaultAgentId, token);
        return BeanUtil.copyToList(hotExamples, SessionVO.Example.class);
    }

    @Override
    public Map<String, List<ChatSessionVO>> queryHistorySession() {
        var token = this.authService.getToken();
        var userId = UserContext.getUser();
        var historySession = this.agentCenterClient.queryHistorySession(defaultAgentId, userId, token);
        if (MapUtil.isEmpty(historySession)) {
            return Collections.emptyMap();
        }
        var result = new LinkedHashMap<String, List<ChatSessionVO>>();
        for (var entry : historySession.entrySet()) {
            result.put(entry.getKey(), BeanUtil.copyToList(entry.getValue(), ChatSessionVO.class));
        }
        return result;
    }

    @Override
    public List<MessageVO> queryBySessionId(String sessionId) {
        var token = this.authService.getToken();
        var userId = UserContext.getUser();
        var messageDTOS = this.agentCenterClient.queryBySessionId(defaultAgentId, userId, sessionId, token);
        return CollStreamUtil.toList(messageDTOS, messageDTO -> {
            var messageVO = BeanUtil.toBeanIgnoreError(messageDTO, MessageVO.class);
            if (messageDTO.getType() != null) {
                messageVO.setType(MessageTypeEnum.valueOf(messageDTO.getType()));
            }
            return messageVO;
        });
    }

    @Override
    public void updateTitle(String sessionId, String title) {
        var token = this.authService.getToken();
        var userId = UserContext.getUser();
        this.agentCenterClient.updateHistorySession(defaultAgentId, userId, sessionId, title, token);
    }

    @Override
    public void deleteHistorySession(String sessionId) {
        var token = this.authService.getToken();
        var userId = UserContext.getUser();
        this.agentCenterClient.deleteHistorySession(defaultAgentId, userId, sessionId, token);
    }
}
