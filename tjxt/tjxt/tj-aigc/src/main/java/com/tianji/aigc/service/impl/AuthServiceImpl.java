package com.tianji.aigc.service.impl;

import cn.hutool.core.util.ObjectUtil;
import com.tianji.aigc.service.AuthService;
import com.tianji.api.client.ac.AgentCenterClient;
import com.tianji.api.dto.ac.AuthRequestDTO;
import lombok.RequiredArgsConstructor;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.stereotype.Service;

import java.time.Duration;

@Service
@RequiredArgsConstructor
public class AuthServiceImpl implements AuthService {

    private final AgentCenterClient agentCenterClient;
    private final StringRedisTemplate stringRedisTemplate;

    @Value("${ac.auth.app_key}")
    private String appKey;

    @Value("${ac.auth.app_secret}")
    private String appSecret;

    public static final String TOKEN_KEY = "AGENT-CENTER-TOKEN";

    @Override
    public String getToken() {
        var ops = this.stringRedisTemplate.opsForValue();
        var cacheToken = ops.get(TOKEN_KEY);
        if (ObjectUtil.isNotEmpty(cacheToken)) {
            return cacheToken;
        }

        var authRequestDTO = AuthRequestDTO.builder()
                .app_key(appKey)
                .app_secret(appSecret)
                .build();

        var authDTO = this.agentCenterClient.auth(authRequestDTO);
        long ttlHours = Math.max(1L, (authDTO.getExpireHours() == null ? 2L : authDTO.getExpireHours()) - 1L);
        ops.set(TOKEN_KEY, authDTO.getToken(), Duration.ofHours(ttlHours));
        return authDTO.getToken();
    }

    public void evictToken() {
        this.stringRedisTemplate.delete(TOKEN_KEY);
    }
}
