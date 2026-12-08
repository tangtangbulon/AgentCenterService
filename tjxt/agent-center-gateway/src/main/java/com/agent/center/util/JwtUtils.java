package com.agent.center.util;

import cn.hutool.crypto.asymmetric.RSA;
import io.jsonwebtoken.ExpiredJwtException;
import io.jsonwebtoken.Jwts;
import lombok.extern.slf4j.Slf4j;

import java.security.PublicKey;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;

/**
 * jwt工具类，校验token，采用RSA非对称加密（解析后的公钥会被缓存）
 */
@Slf4j
public class JwtUtils {

    private static final Map<String, PublicKey> KEY_CACHE = new ConcurrentHashMap<>();

    private static PublicKey resolveKey(String publicKeyStr) {
        return KEY_CACHE.computeIfAbsent(publicKeyStr, k -> new RSA(null, k).getPublicKey());
    }

    /**
     * 校验token
     *
     * @param token        token字符串
     * @param publicKeyStr RSA公钥字符串(Base64 X.509)
     * @return token解密数据，非法或过期返回null
     */
    public static Map<String, Object> checkToken(String token, String publicKeyStr) {
        try {
            return Jwts.parser()
                    .setSigningKey(resolveKey(publicKeyStr))
                    .parseClaimsJws(token)
                    .getBody();
        } catch (ExpiredJwtException e) {
            log.debug("token expired");
        } catch (Exception e) {
            // 不记录原始token，避免泄露凭证
            log.warn("invalid token rejected: {}", e.getClass().getSimpleName());
        }
        return null;
    }

}
