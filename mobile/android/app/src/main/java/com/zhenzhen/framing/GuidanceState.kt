package com.zhenzhen.framing

/**
 * 指引箭头。与文字必须来自同一 [GuidanceState]，不允许分开设置。
 */
enum class GuidanceArrow { NONE, LEFT, RIGHT }

/**
 * 指引文字类型。UI 层据此取字符串资源，避免在逻辑层写死文案。
 */
enum class GuidanceMessage {
    NONE,
    WAITING_FOR_PERSON,
    TURN_LEFT,
    TURN_RIGHT,
    CENTERED,
    PAUSED_MULTIPLE,
}

/**
 * 对外暴露的指引状态。箭头与文字在同一个对象里产出，保证「箭头文字一致」。
 *
 * - [Idle]：无有效数据（初始、过期、异常）。
 * - [WaitingForPerson]：未发现人物。
 * - [TurnLeft] / [TurnRight]：需要转动镜头。
 * - [Centering]：已进入中心带但尚未连续稳定。
 * - [Centered]：已居中（只表示水平位置，不代表最佳构图）。
 * - [PausedMultipleFaces]：出现多个人物，暂停单人指导。
 */
sealed class GuidanceState(val message: GuidanceMessage, val arrow: GuidanceArrow) {

    /** 是否可以提示「已居中」。仅水平位置意义。 */
    val isReady: Boolean get() = this is Centered

    object Idle : GuidanceState(GuidanceMessage.NONE, GuidanceArrow.NONE)
    object WaitingForPerson : GuidanceState(GuidanceMessage.WAITING_FOR_PERSON, GuidanceArrow.NONE)
    object TurnLeft : GuidanceState(GuidanceMessage.TURN_LEFT, GuidanceArrow.LEFT)
    object TurnRight : GuidanceState(GuidanceMessage.TURN_RIGHT, GuidanceArrow.RIGHT)
    object Centering : GuidanceState(GuidanceMessage.NONE, GuidanceArrow.NONE)
    object Centered : GuidanceState(GuidanceMessage.CENTERED, GuidanceArrow.NONE)
    object PausedMultipleFaces : GuidanceState(GuidanceMessage.PAUSED_MULTIPLE, GuidanceArrow.NONE)
}
