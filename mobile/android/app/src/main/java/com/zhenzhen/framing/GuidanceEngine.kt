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
 * - 清空：无脸、多脸、过期数据或异常，立即清空方向与就绪。
 * - 旧回调：序号或时间戳回退的回调一律丢弃，不得复活已清空的状态。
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
     * @param sequence 单调递增序号，由分析器提供
     * @param timestampMillis 该帧的时间戳（毫秒，与 [onObservation] 的 nowMillis 同一时钟）
     * @param faceCount 本帧检测到的人脸数
     * @param previewCenterX 单脸时人脸横向中心在预览中的归一化位置；其余情况为 null
     */
    data class Observation(
        val sequence: Long,
        val timestampMillis: Long,
        val faceCount: Int,
        val previewCenterX: Double?,
    )

    private var lastSequence: Long = Long.MIN_VALUE
    private var lastTimestampMillis: Long = Long.MIN_VALUE
    private var inCenterBand: Boolean = false
    private var bandSinceMillis: Long? = null
    private var state: GuidanceState = GuidanceState.Idle

    /** 当前指引状态。 */
    val current: GuidanceState get() = state

    /** 是否处于中心带（供测试与调试观察，不直接用于 UI）。 */
    val isInCenterBand: Boolean get() = inCenterBand

    /**
     * 处理一帧分析结果。
     *
     * @param nowMillis 当前时间（毫秒），与帧时间戳同一时钟
     */
    fun onObservation(observation: Observation, nowMillis: Long): GuidanceState {
        // 过期数据：不得用于复活状态。
        if (nowMillis - observation.timestampMillis > analysisTimeoutMillis) {
            clearGuidance()
            return state
        }
        // 旧回调 / 乱序回调：一律丢弃，状态保持不变。
        if (observation.sequence <= lastSequence) return state
        if (observation.timestampMillis < lastTimestampMillis) return state

        lastSequence = observation.sequence
        lastTimestampMillis = observation.timestampMillis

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
                    state = GuidanceState.Idle
                    return state
                }
                state = evaluateSingleFace(centerX, observation.timestampMillis)
                state
            }
        }
    }

    /**
     * 定时调用：无新数据超过 [analysisTimeoutMillis] 时清空方向与就绪。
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

    /** 分析异常：立即清空方向与就绪。 */
    fun onError(): GuidanceState {
        clearGuidance()
        return state
    }

    /**
     * 清空方向与就绪。
     * 单调守卫（序号、时间戳）故意保留，防止相机重新绑定后的旧回调复活状态。
     */
    fun reset() {
        clearGuidance()
    }

    private fun evaluateSingleFace(previewCenterX: Double, timestampMillis: Long): GuidanceState {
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

        val since = bandSinceMillis ?: timestampMillis.also { bandSinceMillis = it }
        val stableFor = timestampMillis - since
        return if (stableFor >= stableWindowMillis) GuidanceState.Centered else GuidanceState.Centering
    }

    private fun clearGuidance() {
        inCenterBand = false
        bandSinceMillis = null
        state = GuidanceState.Idle
    }

    companion object {
        const val DEFAULT_ENTER_THRESHOLD: Double = 0.05
        const val DEFAULT_EXIT_THRESHOLD: Double = 0.08
        const val DEFAULT_STABLE_WINDOW_MILLIS: Long = 800L
        const val DEFAULT_ANALYSIS_TIMEOUT_MILLIS: Long = 500L
    }
}
