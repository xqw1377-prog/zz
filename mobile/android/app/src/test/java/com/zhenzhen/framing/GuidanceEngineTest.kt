package com.zhenzhen.framing

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertSame
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * 指引引擎纯逻辑测试：方向、滞回、时间窗、丢失与恢复、多脸、旧帧、异常与箭头文字一致。
 */
class GuidanceEngineTest {

    private fun engine() = GuidanceEngine()

    private fun single(sequence: Long, timestamp: Long, centerX: Double) =
        GuidanceEngine.Observation(sequence, timestamp, 1, centerX)

    private fun none(sequence: Long, timestamp: Long) =
        GuidanceEngine.Observation(sequence, timestamp, 0, null)

    private fun multi(sequence: Long, timestamp: Long) =
        GuidanceEngine.Observation(sequence, timestamp, 2, null)

    // ---------- 方向 ----------

    @Test
    fun 脸在左侧提示镜头向左转() {
        val e = engine()
        assertSame(
            GuidanceState.TurnLeft,
            e.onObservation(single(1, 1000, 0.20), 1000),
        )
    }

    @Test
    fun 脸在右侧提示镜头向右转() {
        val e = engine()
        assertSame(
            GuidanceState.TurnRight,
            e.onObservation(single(1, 1000, 0.80), 1000),
        )
    }

    // ---------- 边界滞回 ----------

    @Test
    fun 进入中心带阈值为百分之五() {
        val e = engine()
        // 偏差 4.9% -> 进入中心带
        assertSame(GuidanceState.Centering, e.onObservation(single(1, 1000, 0.549), 1000))
        assertTrue(e.isInCenterBand)
    }

    @Test
    fun 中心带内偏差未超过百分之八不会退出() {
        val e = engine()
        e.onObservation(single(1, 1000, 0.549), 1000)
        // 偏差 7%：仍在带内，不得给出转向
        assertSame(GuidanceState.Centering, e.onObservation(single(2, 1100, 0.57), 1100))
        // 偏差 7.9%：仍未超过退出阈值 8%，仍不退出
        assertSame(GuidanceState.Centering, e.onObservation(single(3, 1200, 0.579), 1200))
        assertTrue(e.isInCenterBand)
    }

    @Test
    fun 超过百分之八退出中心带并给出方向() {
        val e = engine()
        e.onObservation(single(1, 1000, 0.549), 1000)
        assertSame(GuidanceState.TurnRight, e.onObservation(single(2, 1100, 0.581), 1100))
        assertFalse(e.isInCenterBand)
    }

    @Test
    fun 退出后必须回到百分之五以内才重新进入() {
        val e = engine()
        e.onObservation(single(1, 1000, 0.549), 1000)
        e.onObservation(single(2, 1100, 0.581), 1100) // 退出
        // 偏差 7% 仍不进入
        assertSame(GuidanceState.TurnRight, e.onObservation(single(3, 1200, 0.57), 1200))
        // 偏差 4.9% 才重新进入
        assertSame(GuidanceState.Centering, e.onObservation(single(4, 1300, 0.549), 1300))
    }

    // ---------- 时间窗 ----------

    @Test
    fun 连续稳定八百毫秒才提示已居中() {
        val e = engine()
        assertSame(GuidanceState.Centering, e.onObservation(single(1, 0, 0.5), 0))
        assertSame(GuidanceState.Centering, e.onObservation(single(2, 700, 0.5), 700))
        assertSame(GuidanceState.Centered, e.onObservation(single(3, 800, 0.5), 800))
    }

    @Test
    fun 退出中心带会重置稳定计时() {
        val e = engine()
        e.onObservation(single(1, 0, 0.5), 0)
        e.onObservation(single(2, 800, 0.5), 800)
        assertSame(GuidanceState.Centered, e.current)

        // 退出中心带
        assertSame(GuidanceState.TurnLeft, e.onObservation(single(3, 900, 0.41), 900))
        // 重新进入后必须重新累计 800ms
        assertSame(GuidanceState.Centering, e.onObservation(single(4, 1000, 0.5), 1000))
        assertSame(GuidanceState.Centering, e.onObservation(single(5, 1700, 0.5), 1700))
        assertSame(GuidanceState.Centered, e.onObservation(single(6, 1800, 0.5), 1800))
    }

    // ---------- 丢失与恢复 ----------

    @Test
    fun 无脸立即清空方向与就绪() {
        val e = engine()
        e.onObservation(single(1, 0, 0.5), 0)
        e.onObservation(single(2, 800, 0.5), 800)
        assertSame(GuidanceState.Centered, e.current)

        assertSame(GuidanceState.WaitingForPerson, e.onObservation(none(3, 900), 900))
        assertFalse(e.isInCenterBand)
        assertFalse(e.current.isReady)
    }

    @Test
    fun 人脸重新出现后恢复方向提示() {
        val e = engine()
        e.onObservation(single(1, 0, 0.2), 0)
        assertSame(GuidanceState.TurnLeft, e.current)
        e.onObservation(none(2, 100), 100)
        assertSame(GuidanceState.WaitingForPerson, e.current)
        assertSame(GuidanceState.TurnLeft, e.onObservation(single(3, 200, 0.2), 200))
    }

    @Test
    fun 丢失后稳定计时必须重新累计() {
        val e = engine()
        e.onObservation(single(1, 0, 0.5), 0)
        e.onObservation(single(2, 800, 0.5), 800)
        e.onObservation(none(3, 900), 900)
        // 重新进入中心带，但不得立刻是「已居中」
        assertSame(GuidanceState.Centering, e.onObservation(single(4, 1000, 0.5), 1000))
        assertSame(GuidanceState.Centered, e.onObservation(single(5, 1800, 0.5), 1800))
    }

    // ---------- 多脸 ----------

    @Test
    fun 多个人物时暂停单人指导并清空就绪() {
        val e = engine()
        e.onObservation(single(1, 0, 0.5), 0)
        e.onObservation(single(2, 800, 0.5), 800)
        assertSame(GuidanceState.Centered, e.current)

        assertSame(GuidanceState.PausedMultipleFaces, e.onObservation(multi(3, 900), 900))
        assertFalse(e.isInCenterBand)
        assertFalse(e.current.isReady)
    }

    @Test
    fun 多脸结束后重新开始计时() {
        val e = engine()
        e.onObservation(multi(1, 0), 0)
        assertSame(GuidanceState.Centering, e.onObservation(single(2, 100, 0.5), 100))
        assertSame(GuidanceState.Centered, e.onObservation(single(3, 900, 0.5), 900))
    }

    // ---------- 旧帧 ----------

    @Test
    fun 序号回退的旧回调被丢弃() {
        val e = engine()
        e.onObservation(single(5, 1000, 0.2), 1000)
        assertSame(GuidanceState.TurnLeft, e.current)
        // 旧序号带回一个「已居中」的位置：不得改变状态
        assertSame(GuidanceState.TurnLeft, e.onObservation(single(4, 1050, 0.5), 1050))
    }

    @Test
    fun 时间戳回退的乱序回调被丢弃() {
        val e = engine()
        e.onObservation(single(5, 1000, 0.2), 1000)
        assertSame(GuidanceState.TurnLeft, e.onObservation(single(6, 900, 0.5), 1000))
    }

    @Test
    fun 过期数据不得复活状态() {
        val e = engine()
        e.onObservation(single(1, 1000, 0.5), 1000)
        e.onObservation(single(2, 1800, 0.5), 1800)
        assertSame(GuidanceState.Centered, e.current)

        // 该帧时间戳距当前已超过 500ms：过期，立即清空
        assertSame(GuidanceState.Idle, e.onObservation(single(3, 1200, 0.5), 1800))
        assertFalse(e.isInCenterBand)
    }

    @Test
    fun 清空后旧回调不得复活() {
        val e = engine()
        e.onObservation(single(5, 1000, 0.5), 1000)
        e.onObservation(single(6, 1800, 0.5), 1800)
        // 超时清空
        assertSame(GuidanceState.Idle, e.onTick(2500))
        // 旧序号再次到达：必须被丢弃
        assertSame(GuidanceState.Idle, e.onObservation(single(6, 2400, 0.5), 2400))
        assertSame(GuidanceState.Idle, e.onObservation(single(5, 2400, 0.2), 2400))
    }

    @Test
    fun 超时无新数据时清空方向与就绪() {
        val e = engine()
        e.onObservation(single(1, 1000, 0.2), 1000)
        assertSame(GuidanceState.TurnLeft, e.current)
        assertSame(GuidanceState.TurnLeft, e.onTick(1400)) // 未超时
        assertSame(GuidanceState.Idle, e.onTick(1600)) // 超过 500ms
        assertFalse(e.isInCenterBand)
    }

    @Test
    fun 无任何数据时为空闲() {
        val e = engine()
        assertSame(GuidanceState.Idle, e.current)
        assertSame(GuidanceState.Idle, e.onTick(1000))
    }

    // ---------- 异常 ----------

    @Test
    fun 分析异常立即清空() {
        val e = engine()
        e.onObservation(single(1, 0, 0.5), 0)
        e.onObservation(single(2, 800, 0.5), 800)
        assertSame(GuidanceState.Centered, e.current)
        assertSame(GuidanceState.Idle, e.onError())
        assertFalse(e.isInCenterBand)
    }

    @Test
    fun 单脸但映射失败按异常清空() {
        val e = engine()
        assertSame(
            GuidanceState.Idle,
            e.onObservation(GuidanceEngine.Observation(1, 1000, 1, null), 1000),
        )
    }

    @Test
    fun 重置清空方向与就绪但保留旧回调守卫() {
        val e = engine()
        e.onObservation(single(5, 1000, 0.5), 1000)
        e.reset()
        assertSame(GuidanceState.Idle, e.current)
        // 重置后旧序号仍然不得复活状态
        assertSame(GuidanceState.Idle, e.onObservation(single(5, 1100, 0.2), 1100))
    }

    // ---------- 箭头文字一致 ----------

    @Test
    fun 箭头与文字始终来自同一状态() {
        assertEquals(GuidanceArrow.LEFT, GuidanceState.TurnLeft.arrow)
        assertEquals(GuidanceMessage.TURN_LEFT, GuidanceState.TurnLeft.message)

        assertEquals(GuidanceArrow.RIGHT, GuidanceState.TurnRight.arrow)
        assertEquals(GuidanceMessage.TURN_RIGHT, GuidanceState.TurnRight.message)

        assertEquals(GuidanceArrow.NONE, GuidanceState.Centered.arrow)
        assertEquals(GuidanceMessage.CENTERED, GuidanceState.Centered.message)

        assertEquals(GuidanceArrow.NONE, GuidanceState.WaitingForPerson.arrow)
        assertEquals(GuidanceMessage.WAITING_FOR_PERSON, GuidanceState.WaitingForPerson.message)

        assertEquals(GuidanceArrow.NONE, GuidanceState.PausedMultipleFaces.arrow)
        assertEquals(GuidanceMessage.PAUSED_MULTIPLE, GuidanceState.PausedMultipleFaces.message)

        assertEquals(GuidanceArrow.NONE, GuidanceState.Idle.arrow)
        assertEquals(GuidanceMessage.NONE, GuidanceState.Idle.message)
        assertEquals(GuidanceArrow.NONE, GuidanceState.Centering.arrow)
        assertEquals(GuidanceMessage.NONE, GuidanceState.Centering.message)
    }

    @Test
    fun 只有已居中才具备就绪标志() {
        assertTrue(GuidanceState.Centered.isReady)
        assertFalse(GuidanceState.Centering.isReady)
        assertFalse(GuidanceState.TurnLeft.isReady)
        assertFalse(GuidanceState.TurnRight.isReady)
        assertFalse(GuidanceState.WaitingForPerson.isReady)
        assertFalse(GuidanceState.PausedMultipleFaces.isReady)
        assertFalse(GuidanceState.Idle.isReady)
    }

    // ---------- 分析线程卡死 / 会话隔离 ----------

    @Test
    fun 最后一帧已居中后分析线程不再回调_超时巡检仍会清空() {
        val e = engine()
        e.onObservation(single(1, 0, 0.5), 0)
        e.onObservation(single(2, 800, 0.5), 800)
        assertSame(GuidanceState.Centered, e.current)
        assertTrue(e.current.isReady)

        // 分析线程卡死：不再有任何新帧，只剩界面定时巡检（不依赖下一帧）。
        assertSame(GuidanceState.Centered, e.onTick(1200)) // 距最后一帧 400ms，未超时
        assertSame(GuidanceState.Idle, e.onTick(1301)) // 超过 500ms，主动清空
        assertFalse(e.current.isReady)
        assertFalse(e.isInCenterBand)
    }

    @Test
    fun 相机重新绑定后旧回调被隔离且新会话正常接收() {
        val e = engine()
        e.onObservation(single(5, 1000, 0.2), 1000)
        assertSame(GuidanceState.TurnLeft, e.current)

        // 重新绑定：清空方向与就绪
        e.reset()
        assertSame(GuidanceState.Idle, e.current)

        // 旧会话残留回调（序号更小）不得复活状态
        assertSame(GuidanceState.Idle, e.onObservation(single(5, 1100, 0.2), 1100))
        assertSame(GuidanceState.Idle, e.onObservation(single(4, 1100, 0.2), 1100))

        // 新会话帧（序号更大）正常接收
        assertSame(GuidanceState.TurnRight, e.onObservation(single(7, 1200, 0.8), 1200))
    }

    @Test
    fun 默认阈值为裁决初值() {
        val e = engine()
        assertEquals(0.05, e.enterThreshold, 1e-9)
        assertEquals(0.08, e.exitThreshold, 1e-9)
        assertEquals(800L, e.stableWindowMillis)
        assertEquals(500L, e.analysisTimeoutMillis)
    }
}
