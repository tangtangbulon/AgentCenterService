package com.tianji.aigc.service;

import com.tianji.aigc.vo.ChatSessionVO;
import com.tianji.aigc.vo.MessageVO;
import com.tianji.aigc.vo.SessionVO;

import java.util.List;
import java.util.Map;

public interface ChatSessionService {

    /**
     * 创建会话session
     *
     * @param num 热门问题的数量
     * @return 会话信息
     */
    SessionVO createSession(Integer num);

    /**
     * 获取热门问题列表
     *
     * @param num 热门问题的数量
     * @return 热门问题列表
     */
    List<SessionVO.Example> hotExamples(Integer num);

    /**
     * 查询历史会话列表
     *
     * @return 按时间分组的历史会话
     */
    Map<String, List<ChatSessionVO>> queryHistorySession();

    /**
     * 根据会话id查询会话详情（消息列表）
     *
     * @param sessionId 会话id
     * @return 消息列表
     */
    List<MessageVO> queryBySessionId(String sessionId);

    /**
     * 更新历史会话标题
     *
     * @param sessionId 会话id
     * @param title     新标题
     */
    void updateTitle(String sessionId, String title);

    /**
     * 删除历史会话
     *
     * @param sessionId 会话id
     */
    void deleteHistorySession(String sessionId);

}