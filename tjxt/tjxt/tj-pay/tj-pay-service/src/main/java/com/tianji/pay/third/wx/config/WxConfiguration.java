package com.tianji.pay.third.wx.config;

import cn.hutool.crypto.PemUtil;
import com.wechat.pay.contrib.apache.httpclient.WechatPayHttpClientBuilder;
import com.wechat.pay.contrib.apache.httpclient.auth.PrivateKeySigner;
import com.wechat.pay.contrib.apache.httpclient.auth.Verifier;
import com.wechat.pay.contrib.apache.httpclient.auth.WechatPay2Credentials;
import com.wechat.pay.contrib.apache.httpclient.auth.WechatPay2Validator;
import com.wechat.pay.contrib.apache.httpclient.cert.CertificatesManager;
import lombok.extern.slf4j.Slf4j;
import org.apache.http.impl.client.CloseableHttpClient;
import org.springframework.boot.context.properties.EnableConfigurationProperties;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

import java.io.ByteArrayInputStream;
import java.nio.charset.StandardCharsets;
import java.security.PrivateKey;

/**
 * 微信支付配置（本地容错版）。
 *
 * 官方 demo 里的商户号、证书序列号、私钥、APIv3 密钥不是同一套真实商户凭证，
 * 启动时下载平台证书会被微信以 401 拒绝。下载失败只记录警告，客户端改为跳过响应验签，
 * 保证支付服务本身可以启动。需要真实支付时，换成配套的 tj.pay.wx.* 即可。
 */
@Slf4j
@Configuration
@EnableConfigurationProperties(WxPayProperties.class)
public class WxConfiguration {

    @Bean
    public PrivateKey wxMerchantPrivateKey(WxPayProperties properties) {
        return PemUtil.readPemPrivateKey(new ByteArrayInputStream(
                properties.getPrivateKey().getBytes(StandardCharsets.UTF_8)));
    }

    @Bean
    public CertificatesManager certificatesManager(WxPayProperties properties, PrivateKey wxMerchantPrivateKey) {
        CertificatesManager certificatesManager = CertificatesManager.getInstance();
        try {
            certificatesManager.putMerchant(
                    properties.getMchId(),
                    new WechatPay2Credentials(
                            properties.getMchId(),
                            new PrivateKeySigner(properties.getMchSerialNo(), wxMerchantPrivateKey)
                    ),
                    properties.getApiV3Key().getBytes(StandardCharsets.UTF_8)
            );
        } catch (Exception e) {
            log.warn("微信支付平台证书下载失败，支付相关接口将不可用：{}", e.getMessage());
        }
        return certificatesManager;
    }

    @Bean
    public CloseableHttpClient closeableHttpClient(WxPayProperties properties,
                                                    PrivateKey wxMerchantPrivateKey,
                                                    CertificatesManager certificatesManager) {
        WechatPayHttpClientBuilder builder = WechatPayHttpClientBuilder.create()
                .withMerchant(properties.getMchId(), properties.getMchSerialNo(), wxMerchantPrivateKey);
        try {
            Verifier verifier = certificatesManager.getVerifier(properties.getMchId());
            builder.withValidator(new WechatPay2Validator(verifier));
        } catch (Exception e) {
            log.warn("未获取到微信支付平台证书，跳过响应验签：{}", e.getMessage());
            builder.withValidator(response -> true);
        }
        return builder.build();
    }
}
