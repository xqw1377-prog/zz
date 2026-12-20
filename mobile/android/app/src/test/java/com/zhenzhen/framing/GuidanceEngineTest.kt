package com.zhenzhen.framing

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertSame
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * 指引引擎纯逻辑测试：方向、滞回、连续性、中断重置、丢失与恢复、多脸、旧帧、会话隔离与箭头文字一致。
 */
class GuidanceEngineTest {

    private fun engine(session: Long = SESSION_A): GuidanceEngine =
        GuidanceEngine().also { it.startSession(session) }

    private fun single(sequence: Long, timestamp: Long, centerX: Double, session: Long = SESSION_A) =
        GuidanceEngine.Observation(session, sequence, timestamp, 1, centerX)

    private fun none(sequence: Long, timestamp: Long, session: Long = SESSION_A) =
        GuidanceEngine.Observation(session, sequence, timestamp, 0, null)

    private fun multi(sequence: Long, timestamp: Long, session: Long = SESSION_A) =
        GuidanceEngine.Observation(session, sequence, timestamp, 2, null)

    // ---------- 方向 ----------

    @Test
    fun 脸在左侧提示镜头向左转() {
        val e = engine()
        assertSame(GuidanceState.TurnLeft, e.onObservation(single(1, 1000, 0.20), 1000))
    }

    @Test
    fun 脸在右侧提示镜头向右转() {
        val e = engine()
        assertSame(GuidanceState.TurnRight, e.onObservation(single(1, 1000, 0.80), 1000))
    }

    // ---------- 边界滞回 ----------

    @Test
    fun 进入中心带阈值为百分之五() {
        val e = engine()
        assertSame(GuidanceState.Centering, e.onObservation(single(1, 1000, 0.549), 1000))
        assertTrue(e.isInCenterBand)
    }

    @Test
    fun 中心带内偏差未超过百分之八不会退出() {
        val e = engine()
        e.onObservation(single(1, 1000, 0.549), 1000)
        assertSame(GuidanceState.Centering, e.onObservation(single(2, 1100, 0.57), 1100))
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
        e.onObservation(single(2, 1100, 0.581), 1100)
        assertSame(GuidanceState.TurnRight, e.onObservation(single(3, 1200, 0.57), 1200))
        assertSame(GuidanceState.Centering, e.onObservation(single(4, 1300, 0.549), 1300))
    }

    // ---------- 稳定窗口与连续性 ----------

    @Test
    fun 相邻间隔不超过超时_八百毫秒判定稳定() {
        val e = engine()
        assertSame(GuidanceState.Centering, e.onObservation(single(1, 0, 0.5), 0))
        assertSame(GuidanceState.Centering, e.onObservation(single(2, 400, 0.5), 400))
        assertSame(GuidanceState.Centered, e.onObservation(single(3, 800, 0.5), 800))
    }

    @Test
    fun 零毫秒七百毫秒八百毫秒不得判定连续稳定() {
        // 反例：相邻间隔 700ms 超过 500ms 分析超时，必须重新累计。
        val e = engine()
        assertSame(GuidanceState.Centering, e.onObservation(single(1, 0, 0.5), 0))
        assertSame(GuidanceState.Centering, e.onObservation(single(2, 700, 0.5), 700))
        assertSame(GuidanceState.Centering, e.onObservation(single(3, 800, 0.5), 800))
        assertFalse(e.current.isReady)
    }

    @Test
    fun 每两百毫秒一帧到八百毫秒可判定稳定() {
        val e = engine()
        assertSame(GuidanceState.Centering, e.onObservation(single(1, 0, 0.5), 0))
        assertSame(GuidanceState.Centering, e.onObservation(single(2, 200, 0.5), 200))
        assertSame(GuidanceState.Centering, e.onObservation(single(3, 400, 0.5), 400))
        assertSame(GuidanceState.Centering, e.onObservation(single(4, 600, 0.5), 600))
        assertSame(GuidanceState.Centered, e.onObservation(single(5, 800, 0.5), 800))
    }

    @Test
    fun 间隔超时会重置已累计的稳定时间() {
        val e = engine()
        e.onObservation(single(1, 0, 0.5), 0)
        e.onObservation(single(2, 400, 0.5), 400)
        assertSame(GuidanceState.Centered, e.onObservation(single(3, 800, 0.5), 800))
        // 中断 700ms 后重新进入：必须重新累计
        e.onObservation(single(4, 1500, 0.41), 1500) // 退出中心带
        assertSame(GuidanceState.Centering, e.onObservation(single(5, 1600, 0.5), 1600))
        assertSame(GuidanceState.Centering, e.onObservation(single(6, 2000, 0.5), 2000))
        assertSame(GuidanceState.Centered, e.onObservation(single(7, 2400, 0.5), 2400))
    }

    @Test
    fun 中心带内出现超时间隔必须重新累计() {
        // 0ms、400ms 已累计 400ms；随后出现 600ms 的空档，必须从 1000ms 重新累计。
        val e = engine()
        e.onObservation(single(1, 0, 0.5), 0)
        e.onObservation(single(2, 400, 0.5), 400)
        assertSame(GuidanceState.Centering, e.onObservation(single(3, 1000, 0.5), 1000))
        assertSame(GuidanceState.Centering, e.onObservation(single(4, 1400, 0.5), 1400))
        assertSame(GuidanceState.Centered, e.onObservation(single(5, 1800, 0.5), 1800))
    }

    @Test
    fun 检测中断后偏差百分之七不得沿用退出容差() {
        // 复审缺陷：中断后若保留中心带状态，7% 偏差会沿用 8% 退出容差被当作仍在中心带。
        val e = engine()
        e.onObservation(single(1, 0, 0.5), 0)
        e.onObservation(single(2, 400, 0.5), 400)
        assertSame(GuidanceState.Centered, e.onObservation(single(3, 800, 0.5), 800))

        // 中断 700ms 后重新出现，偏差 7%：必须按 5% 进入阈值重新判断。
        assertSame(GuidanceState.TurnRight, e.onObservation(single(4, 1500, 0.57), 1500))
        assertFalse(e.isInCenterBand)
        assertFalse(e.current.isReady)
    }

    @Test
    fun 检测中断后偏差在百分之五以内可重新进入并重新累计() {
        val e = engine()
        e.onObservation(single(1, 0, 0.5), 0)
        e.onObservation(single(2, 400, 0.5), 400)
        assertSame(GuidanceState.Centered, e.onObservation(single(3, 800, 0.5), 800))

        // 中断后偏差 4%：可以重新进入中心带，但稳定窗口必须从 1500ms 重新累计。
        assertSame(GuidanceState.Centering, e.onObservation(single(4, 1500, 0.54), 1500))
        assertTrue(e.isInCenterBand)
        assertSame(GuidanceState.Centering, e.onObservation(single(5, 1900, 0.54), 1900))
        assertSame(GuidanceState.Centered, e.onObservation(single(6, 2300, 0.54), 2300))
    }

    @Test
    fun 未中断时偏差百分之七仍保留在中心带() {
        // 对照：链路连续时不重置，8% 退出容差仍然生效。
        val e = engine()
        e.onObservation(single(1, 0, 0.5), 0)
        assertSame(GuidanceState.Centering, e.onObservation(single(2, 400, 0.57), 400))
        assertTrue(e.isInCenterBand)
    }

    @Test
    fun 退出中心带会重置稳定计时() {
        val e = engine()
        e.onObservation(single(1, 0, 0.5), 0)
        e.onObservation(single(2, 400, 0.5), 400)
        assertSame(GuidanceState.Centered, e.onObservation(single(3, 800, 0.5), 800))

        assertSame(GuidanceState.TurnLeft, e.onObservation(single(4, 900, 0.41), 900))
        assertSame(GuidanceState.Centering, e.onObservation(single(5, 1000, 0.5), 1000))
        assertSame(GuidanceState.Centering, e.onObservation(single(6, 1400, 0.5), 1400))
        assertSame(GuidanceState.Centered, e.onObservation(single(7, 1800, 0.5), 1800))
    }

    // ---------- 丢失与恢复 ----------

    @Test
    fun 无脸立即清空方向与就绪() {
        val e = engine()
        e.onObservation(single(1, 0, 0.5), 0)
        e.onObservation(single(2, 400, 0.5), 400)
        e.onObservation(single(3, 800, 0.5), 800)
        assertSame(GuidanceState.Centered, e.current)

        assertSame(GuidanceState.WaitingForPerson, e.onObservation(none(4, 900), 900))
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
        e.onObservation(single(2, 400, 0.5), 400)
        e.onObservation(single(3, 800, 0.5), 800)
        e.onObservation(none(4, 900), 900)
        assertSame(GuidanceState.Centering, e.onObservation(single(5, 1000, 0.5), 1000))
        assertSame(GuidanceState.Centering, e.onObservation(single(6, 1400, 0.5), 1400))
        assertSame(GuidanceState.Centered, e.onObservation(single(7, 1800, 0.5), 1800))
    }

    // ---------- 多脸 ----------

    @Test
    fun 多个人物时暂停单人指导并清空就绪() {
        val e = engine()
        e.onObservation(single(1, 0, 0.5), 0)
        e.onObservation(single(2, 400, 0.5), 400)
        e.onObservation(single(3, 800, 0.5), 800)
        assertSame(GuidanceState.Centered, e.current)

        assertSame(GuidanceState.PausedMultipleFaces, e.onObservation(multi(4, 900), 900))
        assertFalse(e.isInCenterBand)
        assertFalse(e.current.isReady)
    }

    @Test
    fun 多脸结束后重新开始计时() {
        val e = engine()
        e.onObservation(multi(1, 0), 0)
        assertSame(GuidanceState.Centering, e.onObservation(single(2, 100, 0.5), 100))
        assertSame(GuidanceState.Centering, e.onObservation(single(3, 500, 0.5), 500))
        assertSame(GuidanceState.Centered, e.onObservation(single(4, 900, 0.5), 900))
    }

    // ---------- 旧帧与过期 ----------

    @Test
    fun 序号回退的旧回调被丢弃() {
        val e = engine()
        e.onObservation(single(5, 1000, 0.2), 1000)
        assertSame(GuidanceState.TurnLeft, e.current)
        assertSame(GuidanceState.TurnLeft, e.onObservation(single(4, 1050, 0.5), 1050))
    }

    @Test
    fun 时间戳回退的乱序回调被丢弃() {
        val e = engine()
        e.onObservation(single(5, 1000, 0.2), 1000)
        assertSame(GuidanceState.TurnLeft, e.onObservation(single(6, 900, 0.5), 1000))
    }

    @Test
    fun 过期旧帧不得清空最新有效状态() {
        val e = engine()
        e.onObservation(single(1, 1000, 0.5), 1000)
        e.onObservation(single(2, 1400, 0.5), 1400)
        e.onObservation(single(3, 1800, 0.5), 1800)
        assertSame(GuidanceState.Centered, e.current)

        // 序号更新但时间戳回退、且已过期：必须丢弃，不得清空最新状态。
        assertSame(GuidanceState.Centered, e.onObservation(single(4, 1200, 0.2), 1900))
        // 序号更旧的过期帧：同样丢弃。
        assertSame(GuidanceState.Centered, e.onObservation(single(2, 1300, 0.2), 1900))
        assertTrue(e.current.isReady)
    }

    @Test
    fun 本帧自身过期时清空方向与就绪() {
        val e = engine()
        e.onObservation(single(1, 1000, 0.5), 1000)
        e.onObservation(single(2, 1400, 0.5), 1400)
        e.onObservation(single(3, 1800, 0.5), 1800)
        assertSame(GuidanceState.Centered, e.current)

        // 序号与时间戳都是最新的，但结果产出时已超过 500ms。
        assertSame(GuidanceState.Idle, e.onObservation(single(4, 2000, 0.5), 2600))
        assertFalse(e.isInCenterBand)
    }

    @Test
    fun 超时无新数据时清空方向与就绪() {
        val e = engine()
        e.onObservation(single(1, 1000, 0.2), 1000)
        assertSame(GuidanceState.TurnLeft, e.current)
        assertSame(GuidanceState.TurnLeft, e.onTick(1400))
        assertSame(GuidanceState.Idle, e.onTick(1600))
        assertFalse(e.isInCenterBand)
    }

    @Test
    fun 清空后旧回调不得复活() {
        val e = engine()
        e.onObservation(single(5, 1000, 0.5), 1000)
        e.onObservation(single(6, 1400, 0.5), 1400)
        assertSame(GuidanceState.Idle, e.onTick(2500))
        assertSame(GuidanceState.Idle, e.onObservation(single(6, 2400, 0.5), 2400))
        assertSame(GuidanceState.Idle, e.onObservation(single(5, 2400, 0.2), 2400))
    }

    @Test
    fun 最后一帧已居中后分析线程不再回调_超时巡检仍会清空() {
        val e = engine()
        e.onObservation(single(1, 0, 0.5), 0)
        e.onObservation(single(2, 400, 0.5), 400)
        e.onObservation(single(3, 800, 0.5), 800)
        assertSame(GuidanceState.Centered, e.current)
        assertTrue(e.current.isReady)

        // 分析线程卡死：不再有任何新帧，只剩界面定时巡检。
        assertSame(GuidanceState.Centered, e.onTick(1200))
        assertSame(GuidanceState.Idle, e.onTick(1301))
        assertFalse(e.current.isReady)
        assertFalse(e.isInCenterBand)
    }

    @Test
    fun 无任何数据时为空闲() {
        val e = engine()
        assertSame(GuidanceState.Idle, e.current)
        assertSame(GuidanceState.Idle, e.onTick(1000))
    }

    // ---------- 会话隔离 ----------

    @Test
    fun 新会话开始时清空方向与就绪() {
        val e = engine(SESSION_A)
        e.onObservation(single(1, 0, 0.5), 0)
        e.onObservation(single(2, 400, 0.5), 400)
        e.onObservation(single(3, 800, 0.5), 800)
        assertSame(GuidanceState.Centered, e.current)

        e.startSession(SESSION_B)
        assertSame(GuidanceState.Idle, e.current)
        assertFalse(e.isInCenterBand)
        assertFalse(e.current.isReady)
        assertEquals(SESSION_B, e.sessionId)
    }

    @Test
    fun 旧会话观测不得影响新会话() {
        val e = engine(SESSION_A)
        e.onObservation(single(1, 1000, 0.2), 1000)
        assertSame(GuidanceState.TurnLeft, e.current)

        e.startSession(SESSION_B)
        // 旧会话迟到的一帧：序号更大，但会话已失效，必须丢弃。
        assertSame(GuidanceState.Idle, e.onObservation(single(2, 1100, 0.5, SESSION_A), 1100))
        assertSame(GuidanceState.Idle, e.current)
    }

    @Test
    fun 旧会话失败不得清空新会话状态() {
        val e = engine(SESSION_A)
        e.onObservation(single(1, 1000, 0.2), 1000)
        e.startSession(SESSION_B)
        e.onObservation(single(2, 1100, 0.5, SESSION_B), 1100)
        e.onObservation(single(3, 1500, 0.5, SESSION_B), 1500)
        e.onObservation(single(4, 1900, 0.5, SESSION_B), 1900)
        assertSame(GuidanceState.Centered, e.current)

        // 旧会话的失败回调：不得清空新会话。
        assertSame(GuidanceState.Centered, e.onFailure(SESSION_A))
        assertTrue(e.current.isReady)

        // 新会话自己的失败才清空。
        assertSame(GuidanceState.Idle, e.onFailure(SESSION_B))
    }

    @Test
    fun 旧会话的过期帧不得清空新会话() {
        val e = engine(SESSION_A)
        e.startSession(SESSION_B)
        e.onObservation(single(1, 1000, 0.5, SESSION_B), 1000)
        assertSame(GuidanceState.Centering, e.current)

        // 旧会话、序号更大、且已过期：三重都不得影响新会话。
        assertSame(GuidanceState.Centering, e.onObservation(single(2, 900, 0.2, SESSION_A), 2000))
    }

    @Test
    fun 相机重新绑定后新会话帧正常接收() {
        val e = engine(SESSION_A)
        e.onObservation(single(5, 1000, 0.2), 1000)
        assertSame(GuidanceState.TurnLeft, e.current)

        e.startSession(SESSION_B)
        assertSame(GuidanceState.Idle, e.current)

        // 旧会话残留回调（序号更小）不得复活状态
        assertSame(GuidanceState.Idle, e.onObservation(single(5, 1100, 0.2, SESSION_A), 1100))
        assertSame(GuidanceState.Idle, e.onObservation(single(4, 1100, 0.2, SESSION_A), 1100))

        // 新会话帧（序号更大）正常接收
        assertSame(GuidanceState.TurnRight, e.onObservation(single(7, 1200, 0.8, SESSION_B), 1200))
    }

    @Test
    fun 重置清空方向与就绪但保留守卫() {
        val e = engine()
        e.onObservation(single(5, 1000, 0.5), 1000)
        e.reset()
        assertSame(GuidanceState.Idle, e.current)
        assertSame(GuidanceState.Idle, e.onObservation(single(5, 1100, 0.2), 1100))
    }

    // ---------- 异常 ----------

    @Test
    fun 当前会话分析异常立即清空() {
        val e = engine()
        e.onObservation(single(1, 0, 0.5), 0)
        e.onObservation(single(2, 400, 0.5), 400)
        e.onObservation(single(3, 800, 0.5), 800)
        assertSame(GuidanceState.Centered, e.current)
        assertSame(GuidanceState.Idle, e.onFailure(SESSION_A))
        assertFalse(e.isInCenterBand)
    }

    @Test
    fun 单脸但映射失败按异常清空() {
        val e = engine()
        assertSame(
            GuidanceState.Idle,
            e.onObservation(GuidanceEngine.Observation(SESSION_A, 1, 1000, 1, null), 1000),
        )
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

    @Test
    fun 默认阈值为裁决初值() {
        val e = engine()
        assertEquals(0.05, e.enterThreshold, 1e-9)
        assertEquals(0.08, e.exitThreshold, 1e-9)
        assertEquals(800L, e.stableWindowMillis)
        assertEquals(500L, e.analysisTimeoutMillis)
    }

    private companion object {
        const val SESSION_A = 1L
        const val SESSION_B = 2L
    }
}
