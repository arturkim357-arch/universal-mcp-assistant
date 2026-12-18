"""MCP-native creative design and motion tools inspired by public agent-skill principles.

Taste adaptation: https://github.com/Leonxlnx/taste-skill (MIT)
Animate adaptation: https://github.com/emilkowalski/skills (MIT)

This module implements focused guidance tools; it is not an upstream installer,
does not bundle upstream scripts/assets, and does not claim browser-based visual QA.
"""
from __future__ import annotations

import re
from typing import Any

MAX_TEXT = 12_000

def _clean(value: str, label: str, limit: int = MAX_TEXT) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label}: укажите непустое значение.")
    value = value.strip()
    if len(value) > limit:
        raise ValueError(f"{label}: максимум {limit} символов.")
    return value


def register_taste_tools(mcp: Any) -> None:
    @mcp.tool()
    def taste_design_direction(
        brief: str,
        medium: str = "web",
        design_variance: int = 6,
        motion_intensity: int = 3,
        visual_density: int = 5,
        constraints: str = "",
    ) -> str:
        """Формирует выразительное арт-направление и систему дизайна по брифу.
        medium: web, product, dashboard, presentation, document, brand, image, medical_visual.
        Три шкалы 1–10: смелость композиции, интенсивность движения, плотность информации.
        """
        try:
            brief = _clean(brief, "brief")
            if medium not in {"web", "product", "dashboard", "presentation", "document", "brand", "image", "medical_visual"}:
                return "Неизвестный medium. Допустимо: web, product, dashboard, presentation, document, brand, image, medical_visual."
            for name, value in (("design_variance", design_variance), ("motion_intensity", motion_intensity), ("visual_density", visual_density)):
                if not isinstance(value, int) or not 1 <= value <= 10:
                    return f"{name} должен быть целым числом от 1 до 10."
            constraints = constraints.strip()[:4000]
            variance = (
                "консервативная и узнаваемая композиция; выразительность через типографику, пропорции и точность"
                if design_variance <= 3 else
                "уверенная авторская композиция; асимметрия и неожиданные акценты только там, где они усиливают смысл"
                if design_variance <= 7 else
                "экспериментальная арт-дирекция; смелая сетка и один сильный визуальный жест, но без ущерба ясности"
            )
            density = (
                "низкая плотность, крупные смысловые блоки, много свободного пространства"
                if visual_density <= 3 else
                "средняя плотность, ясная иерархия, чередование насыщенных и спокойных зон"
                if visual_density <= 7 else
                "высокая информационная плотность, но с группировкой, явной иерархией и читаемыми подписями"
            )
            motion = (
                "почти статичный интерфейс/материал; движение только для обратной связи и понимания состояния"
                if motion_intensity <= 2 else
                "сдержанные переходы и микровзаимодействия; без декоративной анимации ради эффекта"
                if motion_intensity <= 6 else
                "заметная, но целевая хореография; движение объясняет структуру, переход или действие"
            )
            medium_rules = {
                "web": "Сформулируй ценность и следующий шаг в первом экране; продумай мобильную композицию, контраст, доступность и реальные состояния.",
                "product": "Покажи продукт и его ключевой сценарий; интерфейс должен быть функциональным, согласованным и предсказуемым.",
                "dashboard": "Приоритет — сканируемость, точность, сравнение данных и рабочие состояния; избегай декоративных сцен и визуального шума.",
                "presentation": "Один тезис на слайд; меняй композиционный ритм; чередуй схемы, данные, сравнения и короткие текстовые слайды.",
                "document": "Построй редакционную иерархию: заголовки, подзаголовки, акценты, таблицы и интервалы для длинного чтения.",
                "brand": "Определи характер, аудиторию, отличительный визуальный код и правила последовательного применения.",
                "image": "Задай главный объект, точку фокуса, свет, фактуру, палитру, перспективу и намеренное негативное пространство.",
                "medical_visual": "Анатомическая и клиническая точность важнее декора; схематичность, подписи и цветовое кодирование должны помогать пониманию; не выдумывай анатомические детали."
            }
            return (
                "АРТ-ДИРЕКЦИЯ\n"
                f"Носитель: {medium}.\nБриф: {brief}\n"
                f"Вариативность {design_variance}/10: {variance}.\n"
                f"Движение {motion_intensity}/10: {motion}.\n"
                f"Плотность {visual_density}/10: {density}.\n\n"
                "ПРАВИЛА СИСТЕМЫ\n"
                "1. Сначала определи аудиторию, задачу, ключевое сообщение и желаемое действие.\n"
                "2. Выбери одну ясную визуальную идею; не смешивай несколько конкурирующих стилей.\n"
                "3. Зафиксируй типографическую шкалу, ограниченную палитру, сетку, интервалы, радиусы и правила изображений.\n"
                "4. Убери шаблонные AI-приёмы: случайные градиенты, одинаковые карточки, чрезмерные скругления, бессмысленные иконки и декоративные линии.\n"
                "5. Используй конкретные визуальные материалы и достоверные изображения; не выдавай сток за реальный продукт или учреждение.\n"
                "6. Проверь контраст, читаемость, адаптивность и единообразие всех экранов/слайдов.\n"
                f"7. {medium_rules[medium]}\n"
                + (f"Ограничения: {constraints}\n" if constraints else "")
                + "\nПроверка результата: композиция поддерживает смысл; иерархия читается с первого взгляда; нет повторяющихся шаблонов; все элементы имеют функцию. "
                "Это текстовая арт-дирекция, не автоматический просмотр скриншотов или проверка браузером."
            )
        except ValueError as exc:
            return str(exc)

    @mcp.tool()
    def taste_design_critique(
        design_description: str,
        goal: str = "",
        medium: str = "web",
    ) -> str:
        """Критически разбирает описание или спецификацию дизайна; не притворяется визуальным скриншот-аудитом."""
        try:
            design_description = _clean(design_description, "design_description")
            goal = goal.strip()[:2000]
            if medium not in {"web", "product", "dashboard", "presentation", "document", "brand", "image", "medical_visual"}:
                return "Неизвестный medium."
            return (
                f"ДИЗАЙН-КРИТИКА ({medium})\n"
                f"Цель: {goal or 'не задана — сначала уточнить назначение и аудиторию'}\n\n"
                "Оцени по порядку и приводи доказательство из описания, не придумывая увиденное:\n"
                "1. Ясность: понятно ли за несколько секунд, что это и для кого?\n"
                "2. Иерархия: один ли главный фокус; не конкурируют ли заголовки, иллюстрации и CTA?\n"
                "3. Композиция: есть ли ритм и осмысленная асимметрия; не повторяется ли один шаблон?\n"
                "4. Типографика: есть ли контраст уровней, удобная длина строки и читаемый размер?\n"
                "5. Цвет и контраст: палитра ограничена и функциональна; состояния различимы?\n"
                "6. Материалы: изображения подлинны, уместны и не выглядят как случайные заглушки?\n"
                "7. Доступность и адаптивность: контраст, клавиатура, подписи, мобильная версия?\n"
                "8. Функция: каждый визуальный эффект помогает понять, выбрать или выполнить действие?\n\n"
                "ФОРМАТ ОТВЕТА: три главные проблемы по приоритету; что сохранить; конкретные исправления; что нельзя проверить без исходного макета/скриншота. "
                "Это текстовая критика, не визуальный скриншот-аудит. Не выдумывай отсутствующие детали и не заявляй о проведённом визуальном тесте.\n\n"
                f"Материал для критики:\n{design_description}"
            )
        except ValueError as exc:
            return str(exc)


def register_animate_tools(mcp: Any) -> None:
    @mcp.tool()
    def animate_motion_plan(
        component: str,
        interaction: str,
        frequency: str = "occasional",
        purpose: str = "auto",
        existing_motion_tokens: str = "",
        reduced_motion: bool = True,
    ) -> str:
        """Решает, нужна ли анимация, и формирует план/пример CSS с доступностью.
        frequency: keyboard_or_100_daily, frequent, occasional, rare, unknown.
        purpose: auto, feedback, spatial, state, continuity, explanation, delight.
        """
        try:
            component = _clean(component, "component", 200)
            interaction = _clean(interaction, "interaction", 1500)
            allowed_frequency = {"keyboard_or_100_daily", "frequent", "occasional", "rare", "unknown"}
            allowed_purpose = {"auto", "feedback", "spatial", "state", "continuity", "explanation", "delight"}
            if frequency not in allowed_frequency:
                return "frequency: keyboard_or_100_daily, frequent, occasional, rare или unknown."
            if purpose not in allowed_purpose:
                return "purpose: auto, feedback, spatial, state, continuity, explanation или delight."
            if frequency == "keyboard_or_100_daily":
                return (
                    "РЕШЕНИЕ: НЕ ДОБАВЛЯТЬ АНИМАЦИЮ. Для клавиатурных действий и операций 100+ раз в день "
                    "движение замедляет работу. Используй мгновенное изменение состояния и ясную статическую обратную связь. "
                    "Не генерирую CSS-анимацию."
                )
            if frequency == "frequent":
                return (
                    "РЕШЕНИЕ: только почти незаметная обратная связь либо отсутствие движения. "
                    "Не использовать масштабные перемещения, пружины или декоративные эффекты. "
                    "Сначала проверь, достаточно ли мгновенного изменения цвета/состояния."
                )
            purpose_text = {
                "auto": "Определи одну цель из контекста: обратная связь, пространственная связь, индикация состояния, плавность перехода или объяснение.",
                "feedback": "Подтвердить, что действие принято.",
                "spatial": "Показать, откуда появился элемент и куда он уходит.",
                "state": "Сделать изменение состояния понятным.",
                "continuity": "Смягчить резкую смену содержимого.",
                "explanation": "Показать принцип работы; допустимо для обучения и маркетинга.",
                "delight": "Добавить редкий выразительный момент, не мешающий действию."
            }[purpose]
            tokens = existing_motion_tokens.strip()[:3000]
            css = (
                "/* Подставь существующие токены проекта, если они уже определены. */\n"
                ":root {\n"
                "  --motion-ease-out: cubic-bezier(0.23, 1, 0.32, 1);\n"
                "  --motion-ease-in-out: cubic-bezier(0.77, 0, 0.175, 1);\n"
                "}\n"
                f".{re.sub(r'[^a-zA-Z0-9_-]', '-', component.lower())} {{\n"
                "  transition: opacity 180ms var(--motion-ease-out), transform 180ms var(--motion-ease-out);\n"
                "}\n"
                f"@media (hover: hover) and (pointer: fine) {{\n"
                f"  .{re.sub(r'[^a-zA-Z0-9_-]', '-', component.lower())}:hover {{ transform: translateY(-1px); }}\n"
                "}\n"
            )
            reduced = (
                "@media (prefers-reduced-motion: reduce) {\n"
                f"  .{re.sub(r'[^a-zA-Z0-9_-]', '-', component.lower())} {{ transition-duration: 1ms; transform: none !important; }}\n"
                "}\n"
                if reduced_motion else
                "ВНИМАНИЕ: добавь поддержку prefers-reduced-motion перед выпуском.\n"
            )
            return (
                "ПЛАН АНИМАЦИИ\n"
                f"Компонент: {component}. Событие: {interaction}. Частота: {frequency}.\n"
                f"Цель: {purpose_text}\n"
                "Инструмент: начни с CSS transition для простого hover/press/state; WAAPI для программного управления без библиотеки; "
                "Motion только если нужны interruptible springs, жесты или layout/exit-анимации.\n"
                "Свойства: преимущественно transform и opacity; избегай анимации width/height/margin/padding/top/left. "
                "Не используй transition: all и scale(0).\n"
                "Тайминг: обычные UI-переходы держи короче 300 мс; ориентиры — нажатие 100–160 мс, tooltip/popover 125–200 мс, "
                "dropdown 150–250 мс; модальные окна и drawer требуют отдельного обоснования.\n"
                "Кривые: вход/выход ease-out; перемещение ease-in-out; hover/color ease; постоянное движение linear. "
                "Если проект уже имеет токены, используй их, не создавай вторую систему.\n"
                + (f"Существующие токены проекта (приоритетны): {tokens}\n" if tokens else
                   "Токены проекта не переданы: приведённые ниже CSS-кривые — исходные ориентиры, сначала проверь существующую систему.\n")
                + ("\nCSS-ПРИМЕР\n" + css + reduced if frequency in {"occasional", "rare", "unknown"} else "")
                + "\nПроверка: повторный запуск/прерывание, клавиатура, touch без ложного hover, reduced motion и реальное устройство. "
                "Для часто используемых действий не добавляй движение ради декора."
            )
        except ValueError as exc:
            return str(exc)
