from __future__ import annotations

import uuid

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from club_bot.domain.billing import billing_period_label
from club_bot.models import LandingTemplate, Plan, TelegramResource
from club_bot.services.plan_audience import AUDIENCES


def admin_menu() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(
                text="🔎 Знайти оплату / Відновити доступ", callback_data="adm:recover_payment",
            )],
            [
                InlineKeyboardButton(text="📦 Тарифи й доступ", callback_data="adm:plans"),
                InlineKeyboardButton(text="💬 Канали та групи", callback_data="adm:resources"),
            ],
            [
                InlineKeyboardButton(text="📣 Розсилки", callback_data="adm:broadcasts"),
                InlineKeyboardButton(text="📊 Статистика", callback_data="adm:stats"),
            ],
            [
                InlineKeyboardButton(text="✏️ Тексти й кнопки", callback_data="adm:settings"),
                InlineKeyboardButton(text="👮 Адміністратори", callback_data="adm:admins"),
            ],
            [
                InlineKeyboardButton(
                    text="💳 Оплата WayForPay",
                    callback_data="adm:payments",
                ),
                InlineKeyboardButton(
                    text="🌐 HTML-вступ",
                    callback_data="adm:landings",
                ),
            ],
        ]
    )


def back_to_admin() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="← Адмін-меню", callback_data="adm:home")]]
    )


def trial_units_keyboard(nonce: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=label, callback_data=f"adm:trial_unit:{nonce}:{unit}")
         for label, unit in (("Дні", "days"), ("Тижні", "weeks"), ("Місяці", "months"))],
        [InlineKeyboardButton(text="← Назад", callback_data=f"adm:trial_back:{nonce}:price")],
        [InlineKeyboardButton(text="Скасувати", callback_data="adm:home")],
    ])


def trial_back_keyboard(nonce: str, target: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="← Назад", callback_data=f"adm:trial_back:{nonce}:{target}")],
        [InlineKeyboardButton(text="Скасувати", callback_data="adm:home")],
    ])


def trial_confirm_keyboard(nonce: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ Підтвердити", callback_data=f"adm:trial_confirm:{nonce}")],
        [InlineKeyboardButton(
            text="Змінити ціну", callback_data=f"adm:trial_back:{nonce}:edit_price",
        )],
        [InlineKeyboardButton(
            text="Змінити тривалість", callback_data=f"adm:trial_back:{nonce}:edit_duration",
        )],
        [InlineKeyboardButton(text="← Назад", callback_data=f"adm:trial_back:{nonce}:quantity")],
        [InlineKeyboardButton(text="Скасувати", callback_data="adm:home")],
    ])


def plans_keyboard(plans: list[Plan]) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(
                text=(
                    f"{'✅' if plan.is_active else '⏸'} {plan.name} · "
                    f"{plan.price} {plan.currency} / {billing_period_label(plan.billing_months)}"
                ),
                callback_data=f"adm:plan:{plan.id}",
            )
        ]
        for plan in plans
    ]
    rows.append([InlineKeyboardButton(text="➕ Створити тариф", callback_data="adm:plan_new")])
    rows.append(
        [InlineKeyboardButton(text="🗄 Видалені тарифи", callback_data="adm:plans_archived")]
    )
    rows.append([InlineKeyboardButton(text="← Назад", callback_data="adm:home")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def plan_actions_keyboard(plan: Plan, *, can_archive: bool) -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(text="👥 Кому показувати", callback_data=f"adm:aud:{plan.id}")],
        [
            InlineKeyboardButton(text="🎁 Тріал", callback_data=f"adm:plan_trial:{plan.id}"),
            InlineKeyboardButton(
                text="🔗 Оплата з сайту", callback_data=f"adm:plan_link:{plan.id}",
            ),
        ],
        [
            InlineKeyboardButton(
                text="✏️ Змінити назву",
                callback_data=f"adm:plan_name:{plan.id}",
            ),
            InlineKeyboardButton(
                text="💰 Змінити ціну",
                callback_data=f"adm:plan_price:{plan.id}",
            ),
        ],
        [
            InlineKeyboardButton(
                text="💬 Канали та групи",
                callback_data=f"adm:plan_resources:{plan.id}",
            ),
            InlineKeyboardButton(
                text="🗓 Змінити термін",
                callback_data=f"adm:plan_duration:{plan.id}",
            ),
        ],
    ]
    if can_archive:
        rows.append(
            [
                InlineKeyboardButton(
                    text="🗑 Видалити тариф",
                    callback_data=f"adm:plan_delete:{plan.id}",
                )
            ]
        )
    rows.append([InlineKeyboardButton(text="← До тарифів", callback_data="adm:plans")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def plan_audience_keyboard(plan: Plan) -> InlineKeyboardMarkup:
    rows = [[InlineKeyboardButton(
        text=("✓ " if plan.audience == key else "") + label,
        callback_data=f"adm:audset:{plan.id}:{key}",
    )] for key, label in AUDIENCES.items()]
    rows.append([InlineKeyboardButton(text="✏️ Telegram ID", callback_data=f"adm:audids:{plan.id}")])
    rows.append([InlineKeyboardButton(text="← До тарифу", callback_data=f"adm:plan:{plan.id}")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def archived_plans_keyboard(plans: list[Plan]) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(
                text=(
                    f"↩️ {plan.name} · {plan.price} {plan.currency} / "
                    f"{billing_period_label(plan.billing_months)}"
                ),
                callback_data=f"adm:plan_restore:{plan.id}",
            )
        ]
        for plan in plans
    ]
    rows.append([InlineKeyboardButton(text="← До тарифів", callback_data="adm:plans")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def plan_delete_confirm_keyboard(plan_id: uuid.UUID) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="Так, видалити",
                    callback_data=f"adm:plan_del_yes:{plan_id}",
                )
            ],
            [
                InlineKeyboardButton(
                    text="Ні, повернутися",
                    callback_data=f"adm:plan:{plan_id}",
                )
            ],
        ]
    )


def plan_resources_keyboard(
    resources: list[tuple[TelegramResource, bool]],
    *,
    plan_id: uuid.UUID,
) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(
                text=f"{'✅' if selected else '▫️'} {resource.name}",
                callback_data=f"adm:resource:{resource.id}",
            )
        ]
        for resource, selected in resources
    ]
    rows.extend(
        [
            [
                InlineKeyboardButton(
                    text="← До тарифу",
                    callback_data=f"adm:plan:{plan_id}",
                )
            ],
            [InlineKeyboardButton(text="Адмін-меню", callback_data="adm:home")],
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def settings_keyboard() -> InlineKeyboardMarkup:
    fields = [
        ("Кнопка «Про клуб»", "button_about"),
        ("Кнопка «Доєднатися»", "button_join"),
        ("Кнопка «Моя підписка»", "button_subscription"),
        ("Кнопка «Матеріали»", "button_materials"),
        ("Кнопка «Техпідтримка»", "button_support"),
    ]
    rows = [
        [InlineKeyboardButton(text=label, callback_data=f"adm:setting:{key}")]
        for label, key in fields
    ]
    rows[0:0] = [
        [
            InlineKeyboardButton(
                text="👋 Стартове повідомлення",
                callback_data="adm:setting:welcome_text",
            )
        ],
        [
            InlineKeyboardButton(
                text="✅ Повідомлення після оплати",
                callback_data="adm:setting:payment_success_text",
            )
        ],
    ]
    rows.append(
        [
            InlineKeyboardButton(
                text="🖼 Текст, медіа та URL-кнопки",
                callback_data="adm:menu_content",
            )
        ]
    )
    rows.append([InlineKeyboardButton(text="← Назад", callback_data="adm:home")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def payments_keyboard(*, test_mode: bool) -> InlineKeyboardMarkup:
    toggle = (
        InlineKeyboardButton(
            text="🔴 Вимкнути тестовий режим",
            callback_data="adm:payment_test_disable",
        )
        if test_mode
        else InlineKeyboardButton(
            text="🧪 Увімкнути тестовий режим",
            callback_data="adm:payment_test_enable",
        )
    )
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [toggle],
            [InlineKeyboardButton(text="← Адмін-меню", callback_data="adm:home")],
        ]
    )


def landing_templates_keyboard(templates: list[LandingTemplate]) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(
                text=f"🌐 {template.name} · /{template.slug}",
                callback_data=f"adm:landing:{template.id}",
            )
        ]
        for template in templates
    ]
    rows.extend(
        [
            [
                InlineKeyboardButton(
                    text="➕ Додати HTML-шаблон",
                    callback_data="adm:landing_new",
                )
            ],
            [InlineKeyboardButton(text="← Адмін-меню", callback_data="adm:home")],
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def landing_template_actions_keyboard(
    template: LandingTemplate,
    *,
    public_url: str,
) -> InlineKeyboardMarkup:
    template_id = template.id
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="👁 Відкрити сторінку", url=public_url)],
            [
                InlineKeyboardButton(
                    text="📈 Переходи та оплати",
                    callback_data=f"adm:landing_stats:{template_id}",
                )
            ],
            [
                InlineKeyboardButton(
                    text="✏️ Назва",
                    callback_data=f"adm:landing_edit:n:{template_id}",
                ),
                InlineKeyboardButton(
                    text="🔗 Slug",
                    callback_data=f"adm:landing_edit:s:{template_id}",
                ),
            ],
            [
                InlineKeyboardButton(
                    text="🪧 Заголовок",
                    callback_data=f"adm:landing_edit:t:{template_id}",
                ),
                InlineKeyboardButton(
                    text="📣 Назва каналу",
                    callback_data=f"adm:landing_edit:c:{template_id}",
                ),
            ],
            [
                InlineKeyboardButton(
                    text="📝 Опис",
                    callback_data=f"adm:landing_edit:d:{template_id}",
                ),
                InlineKeyboardButton(
                    text="⬇️ Download URL",
                    callback_data=f"adm:landing_edit:u:{template_id}",
                ),
            ],
            [
                InlineKeyboardButton(
                    text="🧩 Замінити HTML",
                    callback_data=f"adm:landing_edit:h:{template_id}",
                ),
                InlineKeyboardButton(
                    text="📥 Завантажити HTML",
                    callback_data=f"adm:landing_html:{template_id}",
                ),
            ],
            [
                InlineKeyboardButton(
                    text="🗑 Видалити",
                    callback_data=f"adm:landing_delete:{template_id}",
                )
            ],
            [InlineKeyboardButton(text="← До шаблонів", callback_data="adm:landings")],
        ]
    )


def landing_template_delete_confirm_keyboard(template_id: uuid.UUID) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="Так, видалити",
                    callback_data=f"adm:landing_del_yes:{template_id}",
                )
            ],
            [
                InlineKeyboardButton(
                    text="Ні, повернутися",
                    callback_data=f"adm:landing:{template_id}",
                )
            ],
        ]
    )


def payment_test_confirm_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="🧪 Увімкнути на 30 хв",
                    callback_data="adm:payment_test_confirm",
                )
            ],
            [InlineKeyboardButton(text="Скасувати", callback_data="adm:payments")],
        ]
    )


def menu_content_keyboard(configured: set[str]) -> InlineKeyboardMarkup:
    actions = [
        ("Про клуб", "about"),
        ("Доєднатися", "join"),
        ("Моя підписка", "subscription"),
        ("Матеріали", "materials"),
        ("Техпідтримка", "support"),
    ]
    rows: list[list[InlineKeyboardButton]] = []
    for label, action in actions:
        row = [
            InlineKeyboardButton(
                text=f"{'✅' if action in configured else '▫️'} {label}",
                callback_data=f"adm:menu_content_edit:{action}",
            )
        ]
        if action in configured:
            row.append(
                InlineKeyboardButton(
                    text="🗑",
                    callback_data=f"adm:menu_content_clear:{action}",
                )
            )
        rows.append(row)
    rows.append([InlineKeyboardButton(text="← До налаштувань", callback_data="adm:settings")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def admins_keyboard(admins: list[tuple[int, bool]]) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(
                text=f"{'🔒' if bootstrap else '❌'} {telegram_id}",
                callback_data="adm:noop" if bootstrap else f"adm:admin_remove:{telegram_id}",
            )
        ]
        for telegram_id, bootstrap in admins
    ]
    rows.extend(
        [
            [InlineKeyboardButton(text="➕ Додати адміністратора", callback_data="adm:admin_add")],
            [InlineKeyboardButton(text="← Назад", callback_data="adm:home")],
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def broadcast_menu() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="➕ Створити розсилку", callback_data="adm:broadcast_new")],
            [
                InlineKeyboardButton(
                    text="🕓 Останні розсилки", callback_data="adm:broadcast_recent"
                )
            ],
            [InlineKeyboardButton(text="← Назад", callback_data="adm:home")],
        ]
    )


def broadcast_target_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Усі користувачі", callback_data="adm:target:all_users")],
            [
                InlineKeyboardButton(
                    text="Лише активні підписники",
                    callback_data="adm:target:active_subscribers",
                )
            ],
        ]
    )


def broadcast_confirm_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🚀 Запустити", callback_data="adm:broadcast_send")],
            [InlineKeyboardButton(text="Скасувати", callback_data="adm:broadcast_cancel")],
        ]
    )


def resource_callback_id(value: str) -> uuid.UUID:
    return uuid.UUID(value)
