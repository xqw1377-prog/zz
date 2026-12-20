package com.zhenzhen.framing

import kotlin.math.abs

/**
 * 单人水平居中指引引擎（纯逻辑，无 Android 依赖）。
 *
 * 规则：
 * - 目标：人脸横向中心落在预览可见区域中心。
 * - 方向：脸在画面左侧 → 镜头向左转；右侧 → 镜头向右转。每次只给一个动作。
 * - 滞回：偏差 ≤ [enterThreshold] 才进入中心带；偏差 > [exitThreshold] 才退出中心带。
 * - 稳定：连续处于中心带 ≥ [stableWindowMillis] 才提示「已居中」；只表示水平位置。
 * - 连续性：**相邻两次有效观测的间隔超过 [analysisTimeoutMillis] 时，视为检测链路中断，
 *   中心带状态完整重置、稳定窗口重新累计**，重新出现时必须再满足进入阈值；
 *   不能仅依赖界面巡检来发现卡顿。
 * - 清空：无脸、多脸、本帧自身过期或异常，立即清空方向与就绪。
 * - 守卫顺序：**先判会话、再判旧序号与旧时间戳、最后才判超时**，
 *   因此过期的旧回调既不会复活状态，也不会误清最新有效状态。
 * - 会话：每次相机重新绑定 / 停止 / 销毁都会 [startSession] 使旧会话失效，
 *   旧会话的成功与失败回调一律丢弃。
 */
class GuidanceEngine(
    val enterThreshold: Double = DEFAULT_ENTER_THRESHOLD,
    val exitThreshold: Double = DEFAULT_EXIT_THRESHOLD,
    val stableWindowMillis: Long = DEFAULT_STABLE_WINDOW_MILLIS,
    val analysisTimeoutMillis: Long = DEFAULT_ANALYSIS_TIMEOUT_MILLIS,
) {

    /**
     * 一帧分析结果。
     *
     * @param sessionId 产生该结果的相机会话标识
     * @param sequence 进程内单调递增序号
     * @param timestampMillis 该帧的时间戳（毫秒，与 [onObservation] 的 nowMillis 同一时钟）
     * @param faceCount 本帧检测到的人脸数
     * @param previewCenterX 单脸时人脸横向中心在预览中的归一化位置；其余情况为 null
     */
    data class Observation(
        val sessionId: Long,
        val sequence: Long,
        val timestampMillis: Long,
        val faceCount: Int,
        val previewCenterX: Double?,
    )

    private var currentSessionId: Long = NO_SESSION
    private var lastSequence: Long = Long.MIN_VALUE
    private var lastTimestampMillis: Long = Long.MIN_VALUE
    private var inCenterBand: Boolean = false
    private var bandSinceMillis: Long? = null
    private var state: GuidanceState = GuidanceState.Idle

    /** 当前指引状态。 */
    val current: GuidanceState get() = state

    /** 当前会话标识；未开始任何会话时为 [NO_SESSION]。 */
    val sessionId: Long get() = currentSessionId

    /** 是否处于中心带（供测试与调试观察，不直接用于 UI）。 */
    val isInCenterBand: Boolean get() = inCenterBand

    /**
     * 开始一个新的相机会话：旧会话立即失效，方向与就绪清空。
     * 单调守卫（序号、时间戳）故意保留，跨会话仍然只接受更新的数据。
     */
    fun startSession(sessionId: Long): GuidanceState {
        currentSessionId = sessionId
        clearGuidance()
        return state
    }

    /**
     * 处理一帧分析结果。
     *
     * @param nowMillis 当前时间（毫秒），与帧时间戳同一时钟
     */
    fun onObservation(observation: Observation, nowMillis: Long): GuidanceState {
        // 1) 旧会话：一律丢弃，不得更新状态。
        if (observation.sessionId != currentSessionId) return state
        // 2) 旧回调 / 乱序回调：先于超时判断丢弃，避免过期旧帧误清最新有效状态。
        if (observation.sequence <= lastSequence) return state
        if (observation.timestampMillis < lastTimestampMillis) return state

        val previousTimestampMillis = lastTimestampMillis
        lastSequence = observation.sequence
        lastTimestampMillis = observation.timestampMillis

        // 3) 本帧自身已过期：清空方向与就绪。
        if (nowMillis - observation.timestampMillis > analysisTimeoutMillis) {
            clearGuidance()
            return state
        }

        // 4) 检测链路中断：中心带完整重置，重新出现时必须再满足进入阈值，
        //    不得沿用退出容差把中断前的「已在中心带」带入新的一段。
        if (previousTimestampMillis != NO_TIMESTAMP &&
            observation.timestampMillis - previousTimestampMillis > analysisTimeoutMillis
        ) {
            inCenterBand = false
            bandSinceMillis = null
        }

        return when {
            observation.faceCount <= 0 -> {
                clearGuidance()
                state = GuidanceState.WaitingForPerson
                state
            }

            observation.faceCount > 1 -> {
                clearGuidance()
                state = GuidanceState.PausedMultipleFaces
                state
            }

            else -> {
                val centerX = observation.previewCenterX
                if (centerX == null || !centerX.isFinite()) {
                    // 映射失败按异常处理：清空方向与就绪。
                    clearGuidance()
                    return state
                }
                state = evaluateSingleFace(
                    previewCenterX = centerX,
                    timestampMillis = observation.timestampMillis,
                )
                state
            }
        }
    }

    /**
     * 分析失败回调。
     * 旧会话的失败不得清空新会话状态。
     */
    fun onFailure(sessionId: Long): GuidanceState {
        if (sessionId != currentSessionId) return state
        clearGuidance()
        return state
    }

    /**
     * 定时调用：无新数据超过 [analysisTimeoutMillis] 时清空方向与就绪。
     * 界面巡检只是兜底，稳定窗口的连续性由 [onObservation] 自行判断。
     */
    fun onTick(nowMillis: Long): GuidanceState {
        if (lastTimestampMillis == Long.MIN_VALUE) {
            state = GuidanceState.Idle
            return state
        }
        if (nowMillis - lastTimestampMillis > analysisTimeoutMillis) {
            clearGuidance()
        }
        return state
    }

    /** 清空方向与就绪；会话与单调守卫保持不变。 */
    fun reset() {
        clearGuidance()
    }

    private fun evaluateSingleFace(
        previewCenterX: Double,
        timestampMillis: Long,
    ): GuidanceState {
        val offset = previewCenterX - 0.5
        val deviation = abs(offset)

        if (!inCenterBand && deviation <= enterThreshold) {
            inCenterBand = true
            bandSinceMillis = timestampMillis
        } else if (inCenterBand && deviation > exitThreshold) {
            inCenterBand = false
            bandSinceMillis = null
        }

        if (!inCenterBand) {
            bandSinceMillis = null
            return if (offset < 0) GuidanceState.TurnLeft else GuidanceState.TurnRight
        }

        // 链路连续性已在 onObservation 中判断：进入本函数时中心带必然是本段连续观测的结果。
        val bandStart = bandSinceMillis ?: timestampMillis
        val stableFor = timestampMillis - bandStart
        return if (stableFor >= stableWindowMillis) GuidanceState.Centered else GuidanceState.Centering
    }

    private fun clearGuidance() {
        inCenterBand = false
        bandSinceMillis = null
        state = GuidanceState.Idle
    }

    companion object {
        const val NO_SESSION: Long = Long.MIN_VALUE
        const val NO_TIMESTAMP: Long = Long.MIN_VALUE
        const val DEFAULT_ENTER_THRESHOLD: Double = 0.05
        const val DEFAULT_EXIT_THRESHOLD: Double = 0.08
        const val DEFAULT_STABLE_WINDOW_MILLIS: Long = 800L
        const val DEFAULT_ANALYSIS_TIMEOUT_MILLIS: Long = 500L
    }
}
