"""PRIME Discord application forms and staff review workflow."""
from __future__ import annotations

import asyncio
import csv
import io
import logging
import time

import runtime_diagnostics
from typing import Any

import discord
from discord import app_commands
from discord.ext import commands, tasks

from interaction_runtime import mark_modal_callback, mark_manual_response
from application_auto_assignment import assign_service_request, process_auto_assignments
from application_review_permissions import may_review_application
from application_role_expiry import safe_subscription_role, process_role_expiries
from application_personal_roles import provision_personal_role, safe_sale_role
from application_ticket_actions import process_ticket_actions
from application_service_rating import ServiceRatingButton
from application_event_embeds import publish_service_event, retry_due_service_events, send_service_decision_dm

from community_applications_store import (
    advance_approval_automation,
    ApplicationStoreError,
    abort_application_review,
    attach_application_review_message,
    begin_application_review,
    create_application_form,
    ensure_community_application_schema,
    finish_application_review,
    get_application_form,
    get_service_checkout,
    get_application_draft,
    save_application_draft,
    get_application_forms,
    get_community_application,
    get_recoverable_application_reviews,
    list_community_applications,
    set_application_form_enabled,
    submit_community_application,
    submission_questions,
    PAYMENT_REFERENCE_KEY,
    confirm_application_payment,
    rate_service_experience,
    register_approval_vote,
    service_payment_quote,
    queue_overdue_service_alerts,
    cancel_free_application,
    submit_service_appeal,
    is_service_blocked,
    add_application_message,
    list_application_messages,
)

logger = logging.getLogger(__name__)


def parse_question_lines(raw: str) -> list[dict[str, Any]]:
    """Parse text, choice, yes/no, attachment-link and conditional application questions."""
    questions: list[dict[str, Any]] = []
    for line in str(raw or "").splitlines():
        line = line.strip()
        if not line:
            continue
        parts = [part.strip() for part in line.split("|")]
        label = parts[0]
        style = parts[1].lower() if len(parts) > 1 and parts[1] else "paragraph"
        required_token = parts[2].lower() if len(parts) > 2 and parts[2] else "required"
        if style not in {"short", "paragraph", "choice", "yes_no", "attachment_url"}:
            raise ApplicationStoreError(
                f"نوع السؤال غير صحيح في «{label[:35]}». استخدم short أو paragraph أو choice أو yes_no أو attachment_url."
            )
        if required_token not in {"required", "optional"}:
            raise ApplicationStoreError(
                f"تحديد الإلزام غير صحيح في «{label[:35]}». استخدم required أو optional."
            )
        options = []
        if style == "choice":
            options = list(dict.fromkeys(
                item.strip()[:80] for item in (parts[3].split(";") if len(parts) > 3 else [])
                if item.strip()
            ))
            if not 2 <= len(options) <= 10:
                raise ApplicationStoreError(
                    f"سؤال الاختيار «{label[:35]}» يحتاج خيارين إلى عشرة بعد علامة | الرابعة."
                )
        depends_on = None
        depends_value = ""
        if len(parts) > 4 and parts[4]:
            condition = parts[4]
            if not condition.startswith("depends_on=") or ":" not in condition:
                raise ApplicationStoreError(
                    f"شرط السؤال «{label[:35]}» غير صحيح. استخدم depends_on=q1:نعم."
                )
            depends_on, depends_value = condition[len("depends_on="):].split(":", 1)
            depends_on = depends_on.strip()
            depends_value = depends_value.strip()
        questions.append({
            "key": f"q{len(questions) + 1}",
            "label": label,
            "style": style,
            "required": required_token == "required",
            "max_length": 500 if style == "attachment_url" else 200 if style in {"short", "choice", "yes_no"} else 1000,
            "options": options,
            "depends_on": depends_on,
            "depends_value": depends_value,
        })
    return questions


class ApplicationQuestionBuilderModal(discord.ui.Modal):
    def __init__(
        self,
        form_name: str,
        description: str,
        review_channel_id: int,
        accepted_role_id: int | None,
        cooldown_hours: int,
    ):
        super().__init__(title="إعداد أسئلة نموذج التقديم")
        self.form_name = form_name
        self.form_description = description
        self.review_channel_id = int(review_channel_id)
        self.accepted_role_id = int(accepted_role_id) if accepted_role_id else None
        self.cooldown_hours = int(cooldown_hours)
        self.questions_input = discord.ui.TextInput(
            label="الأسئلة (سؤال واحد في كل سطر)",
            placeholder="ما خبرتك؟ | paragraph | required\nما رابط أعمالك؟ | short | optional",
            style=discord.TextStyle.paragraph,
            max_length=4000,
            required=True,
        )
        self.add_item(self.questions_input)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None:
            return await interaction.response.send_message("هذا الإعداد متاح داخل السيرفر فقط.", ephemeral=True)
        await interaction.response.defer(ephemeral=True, thinking=True)
        review = getattr(self, "p1_review", None)
        if review is not None:
            if review.binding != (interaction.guild_id, interaction.channel_id, interaction.user.id) or getattr(self, "submitted", False):
                return await interaction.edit_original_response(content="انتهى الطلب أو يخص عضوًا آخر.")
            self.submitted = True
            return await review.deliver(interaction, form=self)
        await self.save_questions(interaction)

    async def save_questions(self, interaction):
        try:
            questions = parse_question_lines(str(self.questions_input.value))
            form = await create_application_form(
                interaction.guild.id,
                self.form_name,
                self.form_description,
                self.review_channel_id,
                self.accepted_role_id,
                self.cooldown_hours,
                questions,
                interaction.user.id,
            )
        except ApplicationStoreError as error:
            return await interaction.edit_original_response(content=f"تعذر إنشاء النموذج: {error}")
        except Exception:
            logger.exception("Could not create application form in guild %s", interaction.guild_id)
            return await interaction.edit_original_response(
                content="حدث خطأ أثناء حفظ النموذج. لم يتم إنشاء نموذج جزئي."
            )
        await interaction.edit_original_response(
            content=(
                f"تم إنشاء نموذج {discord.utils.escape_markdown(form['name'])} "
                f"بالرقم #{form['id']}. يمكن للأعضاء استخدام /apply."
            )
        )


class ApplicationSubmissionWizardView(discord.ui.View):
    """Ephemeral multi-step application wizard; each Discord modal carries at most five fields."""

    def __init__(
        self,
        form: dict[str, Any],
        *,
        answers: dict[str, str] | None = None,
        page: int = 0,
    ):
        super().__init__(timeout=900)
        self.form = form
        self.answers = dict(answers or {})
        self.pages = self._build_pages(form.get("questions", []))
        self.page = max(0, int(page))
        self.total_pages = len(self.pages)
        self._skip_hidden_pages()
        self.continue_button = discord.ui.Button(
            label=self._button_label(),
            style=discord.ButtonStyle.primary,
        )
        self.continue_button.callback = self._continue
        self.add_item(self.continue_button)

    @staticmethod
    def _build_pages(questions: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
        """Keep each page within five fields and put dependent questions after their parent."""
        pages: list[list[dict[str, Any]]] = []
        current: list[dict[str, Any]] = []
        current_keys: set[str] = set()
        for question in questions:
            dependency = question.get("depends_on")
            if current and (len(current) >= 5 or dependency in current_keys):
                pages.append(current)
                current = []
                current_keys = set()
            current.append(question)
            current_keys.add(str(question.get("key") or ""))
        if current:
            pages.append(current)
        return pages

    def _page_questions(self) -> list[dict[str, Any]]:
        if not 0 <= self.page < self.total_pages:
            return []
        visible = []
        for question in self.pages[self.page]:
            dependency = question.get("depends_on")
            if (
                dependency
                and dependency in self.answers
                and self.answers.get(dependency, "") != question.get("depends_value")
            ):
                continue
            visible.append(question)
        return visible

    def _skip_hidden_pages(self) -> None:
        while self.page < self.total_pages and not self._page_questions():
            self.page += 1

    def _button_label(self) -> str:
        if self.page <= 0:
            return "ابدأ التقديم"
        return f"تابع · الخطوة {self.page + 1} من {self.total_pages}"[:80]

    @mark_modal_callback
    async def _continue(self, interaction: discord.Interaction) -> None:
        self._skip_hidden_pages()
        if self.page >= self.total_pages:
            return await interaction.response.send_message(
                "اكتملت خطوات هذا النموذج. أعد تشغيل /apply إذا أردت تقديم طلب جديد.",
                ephemeral=True,
            )
        await interaction.response.send_modal(
            ApplicationSubmissionModal(self.form, wizard=self)
        )


class ApplicationSubmissionModal(discord.ui.Modal):
    _interaction_runtime_private_submit = True

    def __init__(
        self,
        form: dict[str, Any],
        *,
        wizard: ApplicationSubmissionWizardView | None = None,
    ):
        self.form = form
        self.wizard = wizard
        self.page = wizard.page if wizard is not None else 0
        questions = (
            wizard._page_questions()
            if wizard is not None
            else form["questions"][:5]
        )
        title = f"تقديم · {form['name']}"
        if wizard is not None:
            title += f" · {self.page + 1}/{wizard.total_pages}"
        super().__init__(title=title[:45])
        self.inputs: list[tuple[str, discord.ui.TextInput]] = []
        for question in questions:
            placeholder = (
                question.get("placeholder")
                or ("الخيارات: " + " / ".join(question.get("options", [])) if question["style"] == "choice"
                    else "اكتب نعم أو لا" if question["style"] == "yes_no"
                    else "ألصق رابط المرفق" if question["style"] == "attachment_url" else None)
            )
            dependency = question.get("depends_on")
            dependency_matches = (
                not dependency
                or (
                    wizard is not None
                    and dependency in wizard.answers
                    and wizard.answers.get(dependency, "") == question.get("depends_value")
                )
            )
            field = discord.ui.TextInput(
                label=question["label"][:45],
                placeholder=placeholder[:100] if placeholder else None,
                style=(
                    discord.TextStyle.paragraph
                    if question["style"] == "paragraph"
                    else discord.TextStyle.short
                ),
                required=bool(question["required"] and dependency_matches),
                max_length=int(question["max_length"]),
                default=(wizard.answers.get(question["key"], "")[:int(question["max_length"])] if wizard is not None else None),
            )
            self.inputs.append((question["key"], field))
            self.add_item(field)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        cog = interaction.client.get_cog("Applications")
        if cog is None or interaction.guild is None:
            return await interaction.response.send_message(
                "نظام التقديمات غير متاح في هذه اللحظة.", ephemeral=True
            )

        answers = {key: str(field.value) for key, field in self.inputs}
        if self.wizard is not None:
            merged_answers = dict(self.wizard.answers)
            merged_answers.update(answers)
            next_wizard = ApplicationSubmissionWizardView(
                self.form,
                answers=merged_answers,
                page=self.page + 1,
            )
            try:
                await save_application_draft(interaction.guild.id, self.form["id"], interaction.user.id, merged_answers)
            except ApplicationStoreError as error:
                return await interaction.response.send_message(f"تعذر حفظ المسودة: {error}", ephemeral=True)
            if next_wizard.page < next_wizard.total_pages:
                return await interaction.response.send_message(
                    f"تم حفظ الخطوة {self.page + 1}. أكمل الخطوة التالية لإرسال الطلب.",
                    view=next_wizard,
                    ephemeral=True,
                )
            answers = merged_answers

        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            application = await submit_community_application(
                interaction.guild.id,
                self.form["id"],
                interaction.user.id,
                interaction.user.display_name,
                answers,
                expected_payment=self.form.get("_payment_quote", self.form.get("service", {}).get("payment", {"method": "free"})),
                coupon=self.form.get("_coupon", ""),
                expected_questions=[q for q in self.form["questions"] if q["key"] != PAYMENT_REFERENCE_KEY],
                expected_delivery=(self.form.get("service", {}).get("kind", "application"), self.form.get("accepted_role_id")),
            )
        except ApplicationStoreError as error:
            return await interaction.edit_original_response(content=f"لم يتم إرسال الطلب: {error}")
        except Exception:
            logger.exception("Application submission failed in guild %s", interaction.guild_id)
            return await interaction.edit_original_response(
                content="تعذر حفظ الطلب حالياً. لم يتم إرسال إجاباتك إلى قناة المراجعة."
            )
        await interaction.edit_original_response(
            content=f"تم استلام طلبك رقم #{application['id']}. ستصلك نتيجة المراجعة عبر رسالة خاصة."
        )
        try:
            reviewer=await assign_service_request(interaction.guild,application)
            if reviewer:
                application["assigned_reviewer_id"]=reviewer
        except Exception:
            logger.exception("Automatic assignment failed for request %s",application["id"])
        published = await cog.publish_application_for_review(interaction, self.form, application)
        await publish_service_event(interaction.guild, application, "operations", "استلام طلب جديد")
        if not published:
            await interaction.followup.send(
                "تم حفظ طلبك بنجاح، لكن تعذر نشره في قناة المراجعة. "
                "أبلغ الإدارة لعرضه يدوياً عبر /services applications_pending ثم /services application_view.",
                ephemeral=True,
            )


class ApplicationServiceButton(discord.ui.Button):
    def __init__(self, form: dict[str, Any]):
        super().__init__(
            label=str(form["name"])[:80],
            emoji=form.get("service", {}).get("icon", "📋"),
            style=discord.ButtonStyle.primary,
            row=0,
        )
        self.form_id = int(form["id"])

    @mark_modal_callback
    async def callback(self, interaction: discord.Interaction) -> None:
        started = time.perf_counter()
        form, blocked, draft = await get_service_checkout(interaction.guild_id, self.form_id, interaction.user.id)
        runtime_diagnostics.record_timing("services.checkout_read", (time.perf_counter() - started) * 1000.0)
        if not form or not form["enabled"]:
            return await interaction.response.send_message(
                "هذه الخدمة لم تعد متاحة.", ephemeral=True,
            )
        if form.get("service", {}).get("availability") == "paused":
            return await interaction.response.send_message("الخدمة متوقفة مؤقتاً.", ephemeral=True)
        if blocked:
            return await interaction.response.send_message("لا يمكنك استخدام خدمات هذا السيرفر حالياً.", ephemeral=True)
        try:
            await open_service_submission(interaction, form, draft)
        finally:
            runtime_diagnostics.record_timing("services.checkout_response", (time.perf_counter() - started) * 1000.0)


async def open_service_submission(interaction, form, draft, coupon=""):
    service = form.get("service", {})
    guild = interaction.guild
    if service.get("kind") == "role_sale":
        role = guild.get_role(int(form.get("accepted_role_id") or 0)) if guild else None
        if guild is None or not safe_sale_role(role, guild.me):
            return await interaction.response.send_message("هذه الرتبة غير متاحة للشراء حالياً؛ تواصل مع الإدارة قبل الدفع.", ephemeral=True)
        if not service.get("duration_days") and role in getattr(interaction.user, "roles", []):
            return await interaction.response.send_message("لديك هذه الرتبة بالفعل.", ephemeral=True)
    if service.get("kind") == "personal_role" and (guild is None or guild.me is None or not guild.me.guild_permissions.manage_roles):
        return await interaction.response.send_message("خدمة الرتبة الشخصية غير متاحة حالياً؛ تواصل مع الإدارة قبل الدفع.", ephemeral=True)
    try:
        payment = service_payment_quote(form, coupon)
    except ApplicationStoreError as error:
        return await interaction.response.send_message(str(error), ephemeral=True)
    if payment["method"] != "free":
        form = {**form, "questions": submission_questions(form), "_payment_quote": payment, "_coupon": coupon}
        draft.pop(PAYMENT_REFERENCE_KEY, None)  # Never reuse an old payment reference automatically.
        details = f"**ملخص الطلب**\nالسعر: {payment['amount']} {payment['currency']}\n{payment['instructions']}"
        if service.get("kind") == "role_sale":
            details += "\nالتسليم: تمنح الرتبة بعد تأكيد الدفع وقبول الطلب."
        elif service.get("kind") == "personal_role":
            details += "\nالتسليم: تُنشأ رتبة خاصة باسمك ولونك بعد الموافقة."
        if form["service"].get("duration_days"):
            details += f"\nمدة الاشتراك: {form['service']['duration_days']} يوم من القبول (لا تجديد تلقائي)."
        if payment.get("discount_percent"):
            details += f"\nخصم {payment['discount_percent']}% · السعر السابق {payment['original_amount']}"
        elif form["service"].get("promotion", {}).get("code"):
            details += f"\nإذا عندك كوبون استخدم /services service_coupon مع رقم الخدمة {form['id']} قبل الدفع."
        if payment.get("url"):
            details += "\nرابط دفع خارجي يحدده مسؤول السيرفر: " + payment["url"]
        details += "\nلا ترسل بيانات البطاقة أو كلمة المرور. يلزم تحقق الإدارة من رقم العملية."
        return await interaction.response.send_message(
            details, view=ApplicationSubmissionWizardView(form, answers=draft), ephemeral=True,
            allowed_mentions=discord.AllowedMentions.none(), suppress_embeds=True,
        )
    if draft:
        return await interaction.response.send_message(
            "عندك مسودة محفوظة. أكملها من حيث توقفت.",
            view=ApplicationSubmissionWizardView(form, answers=draft), ephemeral=True,
        )
    if len(form["questions"]) > 5:
        return await interaction.response.send_message(
            f"هذا النموذج يتكون من {len(form['questions'])} سؤالاً موزعة على خطوات. اضغط للبدء.",
            view=ApplicationSubmissionWizardView(form),
            ephemeral=True,
        )
    await interaction.response.send_modal(ApplicationSubmissionModal(form))


class ApplicationFormsView(discord.ui.View):
    PAGE_SIZE = 4
    STATUS_LABELS = {
        "pending": "بانتظار المراجعة",
        "reviewing": "قيد المراجعة",
        "approved": "مقبول",
        "rejected": "مرفوض",
    }

    def __init__(
        self, forms: list[dict[str, Any]], *, guild_id: int, user_id: int,
    ):
        super().__init__(timeout=600)
        self.all_forms = forms
        self.forms = forms
        self.guild_id = guild_id
        self.user_id = user_id
        self.page = 0
        self.page_count = max(1, (len(forms) + self.PAGE_SIZE - 1) // self.PAGE_SIZE)
        self._update_page()
        categories = sorted({f.get("service", {}).get("category", "عام") for f in forms})
        if categories:
            select = discord.ui.Select(placeholder="اختر تصنيف الخدمات", row=2, options=[discord.SelectOption(label="كل الخدمات", value="0")] + [discord.SelectOption(label=category[:100], value=str(i+1)) for i, category in enumerate(categories[:24])])
            async def choose(interaction):
                index = int(select.values[0])
                self.forms = self.all_forms if index == 0 else [f for f in self.all_forms if f.get("service", {}).get("category", "عام") == categories[index-1]]
                self.page = 0
                self.page_count = max(1, (len(self.forms) + self.PAGE_SIZE - 1) // self.PAGE_SIZE)
                self._update_page()
                await interaction.response.edit_message(embed=self.embed(), view=self)
            select.callback = choose
            self.add_item(select)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        return interaction.guild_id == self.guild_id and interaction.user.id == self.user_id

    def _page_forms(self) -> list[dict[str, Any]]:
        start = self.page * self.PAGE_SIZE
        return self.forms[start:start + self.PAGE_SIZE]

    def _update_page(self) -> None:
        for item in list(self.children):
            if isinstance(item, ApplicationServiceButton):
                self.remove_item(item)
        for form in self._page_forms():
            self.add_item(ApplicationServiceButton(form))
        self.previous.disabled = self.page == 0
        self.next_page.disabled = self.page == self.page_count - 1

    def embed(self) -> discord.Embed:
        embed = discord.Embed(
            title="مركز خدمات إيجوس",
            description=(
                "١. اختر التصنيف إذا رغبت.\n٢. اضغط اسم الخدمة لفتح الطلب.\n٣. تابع حالة طلبك من زر «طلباتي»."
                if self.forms else "لا توجد خدمات متاحة حالياً."
            ),
            color=discord.Color.blurple(),
        )
        for form in self._page_forms():
            name = discord.utils.escape_markdown(str(form["name"]))
            description = discord.utils.escape_markdown(str(form.get("description") or "نموذج طلب"))
            service = form.get("service", {})
            category = discord.utils.escape_markdown(service.get("category", "عام"))
            conditions = discord.utils.escape_markdown(service.get("conditions", ""))
            kind_label = {"application": "طلب خدمة", "role_sale": "شراء رتبة", "personal_role": "إنشاء رتبة شخصية"}.get(service.get("kind"), "طلب خدمة")
            details = f"**{kind_label} · {category}**\n{description[:450]}"
            if service.get("kind") == "personal_role":
                details += "\nاختر الاسم واللون عند تقديم الطلب."
            if service.get("featured"):
                details += "\n⭐ خدمة مميزة"
            if service.get("availability") == "paused":
                details += "\nمتوقفة مؤقتاً"
            if service.get("hours"):
                details += "\nساعات العمل: " + discord.utils.escape_markdown(service["hours"])
            if service.get("sla_hours"):
                details += f"\nالهدف الزمني للمراجعة: {service['sla_hours']} ساعة"
            if conditions:
                details += f"\nالشروط: {conditions}"
            payment = service_payment_quote(form)
            details += "\nمجانية" if payment["method"] == "free" else f"\nالسعر: {payment['amount']} {payment['currency']}"
            if payment.get("discount_percent"):
                details += f" · خصم {payment['discount_percent']}%"
            details += f"\nمعرّف الخدمة: {form['id']}"
            embed.add_field(name=f"{service.get('icon', '📋')} {name[:240]}", value=details[:1000], inline=False)
        page_forms = self._page_forms()
        if len(page_forms) == 1 and page_forms[0].get("service", {}).get("banner"):
            embed.set_image(url=page_forms[0]["service"]["banner"])
        if self.page_count > 1:
            embed.set_footer(text=f"صفحة {self.page + 1} من {self.page_count}")
        return embed

    @discord.ui.button(label="السابق", style=discord.ButtonStyle.secondary, row=1)
    async def previous(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        self.page = max(0, self.page - 1)
        self._update_page()
        await interaction.response.edit_message(embed=self.embed(), view=self)

    @discord.ui.button(label="التالي", style=discord.ButtonStyle.secondary, row=1)
    async def next_page(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        self.page = min(self.page_count - 1, self.page + 1)
        self._update_page()
        await interaction.response.edit_message(embed=self.embed(), view=self)

    @discord.ui.button(label="طلباتي", emoji="📬", style=discord.ButtonStyle.secondary, row=1)
    @mark_manual_response
    async def my_requests(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await interaction.response.defer(ephemeral=True, thinking=True)
        requests = await list_community_applications(
            self.guild_id, status="all", limit=10, user_id=interaction.user.id,
        )
        embed = discord.Embed(
            title="طلباتي • متابعة الحالة",
            description="لا توجد طلبات لهذا السيرفر حتى الآن." if not requests else None,
            color=discord.Color.blurple(),
        )
        for request in requests:
            name = discord.utils.escape_markdown(request["form_name"])
            embed.add_field(
                name=f"#{request['id']} · {name[:100]}",
                value=(("ملغى من العضو" if request.get("cancelled_at") else self.STATUS_LABELS[request["status"]])
                       + (" · اعتراض قيد المراجعة" if request.get("appeal_status") == "pending" else "")
                       + (" · مطلوب معلومات إضافية" if request["status"] == "pending" and request.get("latest_message_kind") == "request" else "")
                       + (" · الدفع بانتظار التحقق" if request.get("payment_status") == "awaiting_verification" else " · تم التحقق من الدفع" if request.get("payment_status") == "verified" else " · تم تسجيل الاسترداد" if request.get("payment_status") == "refunded" else "")
                       + ("\n" + discord.utils.escape_markdown(request["latest_message"])[:240] if request.get("latest_message") else "")),
                inline=False,
            )
        from request_navigation import RequestPicker
        options = {"view": RequestPicker(interaction.user.id, self.guild_id, requests)} if requests else {}
        await interaction.followup.send(embed=embed, ephemeral=True, allowed_mentions=discord.AllowedMentions.none(), **options)


def build_catalog_panel_embed() -> discord.Embed:
    return discord.Embed(
        title="مركز خدمات إيجوس",
        description="**كيف تستخدم المركز؟**\n١. اضغط الزر أدناه لتصفح الخدمات.\n٢. اختر الخدمة وأكمل الأسئلة المطلوبة.\n٣. تابع حالة الطلب عبر «طلباتي».\n\nطلباتك وإجاباتك تُعرض لك بشكل خاص.",
        color=discord.Color.blurple(),
    )


class ApplicationCatalogPanel(discord.ui.View):
    """A restart-safe public launcher; the catalog itself is always private."""

    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="تصفح الخدمات وتقديم طلب", emoji="📋",
                       style=discord.ButtonStyle.primary,
                       custom_id="prime:applications:catalog:v1")
    @mark_manual_response
    async def open_catalog(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if interaction.guild_id is None:
            return await interaction.response.send_message("استخدم الخدمة داخل السيرفر.", ephemeral=True)
        await interaction.response.defer(ephemeral=True, thinking=True)
        forms = await get_application_forms(interaction.guild_id, enabled_only=True)
        catalog = ApplicationFormsView(forms, guild_id=interaction.guild_id, user_id=interaction.user.id)
        await interaction.edit_original_response(embed=catalog.embed(), view=catalog)


class ApplicationReviewView(discord.ui.View):
    """Persistent, submission-specific decision buttons."""
    def __init__(self, application_id: int):
        super().__init__(timeout=None)
        self.application_id = int(application_id)
        approve = discord.ui.Button(
            label="قبول",
            style=discord.ButtonStyle.success,
            custom_id=f"prime:application:{self.application_id}:approve",
        )
        reject = discord.ui.Button(
            label="رفض",
            style=discord.ButtonStyle.danger,
            custom_id=f"prime:application:{self.application_id}:reject",
        )
        approve.callback = self._approve
        reject.callback = self._reject
        self.add_item(approve)
        self.add_item(reject)
        payment = discord.ui.Button(label="تأكيد الدفع", style=discord.ButtonStyle.secondary, custom_id=f"prime:application:{self.application_id}:payment")
        payment.callback = self._confirm_payment
        self.add_item(payment)

    async def _confirm_payment(self, interaction: discord.Interaction) -> None:
        if interaction.guild_id is None or not isinstance(interaction.user, discord.Member) or not interaction.user.guild_permissions.manage_guild:
            return await interaction.response.send_message("تحتاج صلاحية إدارة السيرفر.", ephemeral=True)
        application=await get_community_application(interaction.guild_id,self.application_id)
        if not await may_review_application(interaction.guild,application,interaction.user):
            return await interaction.response.send_message("المراجعة مخصصة لفريق الخدمة.",ephemeral=True)
        changed = await confirm_application_payment(interaction.guild_id, self.application_id, interaction.user.id)
        await interaction.response.send_message("تم تسجيل تحقق الدفع اليدوي." if changed else "لا يوجد دفع قابل للتأكيد لهذا الطلب.", ephemeral=True)
        if changed:
            application = await get_community_application(interaction.guild_id, self.application_id)
            if application:
                await publish_service_event(interaction.guild, application, "operations", "تأكيد الدفع الخارجي")

    @mark_manual_response
    async def _approve(self, interaction: discord.Interaction) -> None:
        cog = interaction.client.get_cog("Applications")
        if cog is None:
            return await interaction.response.send_message("نظام التقديمات غير متاح.", ephemeral=True)
        await cog.review_application(interaction, self.application_id, "approved")

    @mark_manual_response
    async def _reject(self, interaction: discord.Interaction) -> None:
        cog = interaction.client.get_cog("Applications")
        if cog is None:
            return await interaction.response.send_message("نظام التقديمات غير متاح.", ephemeral=True)
        await cog.review_application(interaction, self.application_id, "rejected")


class Applications(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self._delivery_queue = asyncio.Queue(maxsize=100)
        self._delivery_workers = []
        self._delivery_keys = set()

    async def cog_load(self):
        self.bot.add_dynamic_items(ServiceRatingButton)
        self._delivery_workers = [asyncio.create_task(self._run_delivery_queue()) for _ in range(2)]
        self.service_delivery_worker.start()

    async def cog_unload(self):
        self.service_delivery_worker.cancel()
        self.bot.remove_dynamic_items(ServiceRatingButton)
        for worker in self._delivery_workers:
            worker.cancel()
        await asyncio.gather(*self._delivery_workers, return_exceptions=True)

    def queue_service_delivery(self, guild_id, application_id):
        """Wake the immediate workers; persistent DB records remain the fallback."""
        key = (int(guild_id), int(application_id))
        if key in self._delivery_keys:
            return
        try:
            self._delivery_queue.put_nowait(key)
        except asyncio.QueueFull:
            logger.warning("Service delivery queue full; periodic recovery will process request %s", application_id)
        else:
            self._delivery_keys.add(key)

    async def _run_delivery_queue(self):
        await self.bot.wait_until_ready()
        while True:
            guild_id, application_id = await self._delivery_queue.get()
            try:
                started = time.perf_counter()
                for _ in range(12):
                    progress = await advance_approval_automation(guild_id, application_id)
                    await retry_due_service_events(self.bot, guild_id, application_id)
                    await process_ticket_actions(self.bot, guild_id, application_id)
                    if not progress:
                        break
                runtime_diagnostics.record_timing("services.approval_delivery", (time.perf_counter()-started)*1000)
            except Exception:
                logger.exception("Immediate service delivery failed for %s", application_id)
            finally:
                self._delivery_keys.discard((guild_id, application_id))
                self._delivery_queue.task_done()

    @tasks.loop(minutes=2)
    async def service_delivery_worker(self):
        try:
            await process_auto_assignments(self.bot)
            await queue_overdue_service_alerts()
            for _ in range(12):
                await advance_approval_automation()
                await retry_due_service_events(self.bot)
                await process_ticket_actions(self.bot)
            await process_role_expiries(self.bot)
        except Exception:
            logger.exception("Service delivery worker failed")

    @service_delivery_worker.before_loop
    async def before_service_delivery_worker(self):
        await self.bot.wait_until_ready()

    async def publish_application_for_review(
        self,
        interaction: discord.Interaction,
        form: dict[str, Any],
        application: dict[str, Any],
    ) -> bool:
        guild = interaction.guild
        if guild is None:
            return False
        channel = guild.get_channel(int(application.get("review_channel_id") or form["review_channel_id"]))
        if not isinstance(channel, discord.TextChannel) or channel.permissions_for(guild.default_role).view_channel:
            logger.error(
                "Application %s saved but review channel %s is unavailable in guild %s",
                application["id"], form["review_channel_id"], guild.id,
            )
            return False
        embed = self.build_application_embed({**form, "name": application["form_name"], "questions": application["questions"]}, application)
        message = None
        try:
            message = await channel.send(
                embed=embed,
                view=ApplicationReviewView(application["id"]),
                allowed_mentions=discord.AllowedMentions.none(),
            )
            attached = await attach_application_review_message(
                guild.id, application["id"], channel.id, message.id
            )
            if not attached:
                logger.error("Review message sent but could not persist its ID for application %s", application["id"])
                try:
                    await message.edit(view=None)
                except discord.HTTPException:
                    logger.exception("Could not disable orphaned review controls for application %s", application["id"])
                return False
            if dispatch := getattr(self.bot, "dispatch", None):
                dispatch("prime_service_created", guild.id, "application_new", application["id"], form.get("id"))
            return True
        except Exception:
            logger.exception("Application %s saved but its review message could not be published", application["id"])
            if message is not None:
                try:
                    await message.edit(view=None)
                except discord.HTTPException:
                    logger.exception("Could not disable orphaned review controls for application %s", application["id"])
            return False

    @staticmethod
    def build_application_embed(form: dict[str, Any], application: dict[str, Any]) -> discord.Embed:
        embed = discord.Embed(
            title=f"طلب تقديم جديد · {form['name']}"[:256],
            description=(
                f"رقم الطلب: #{application['id']}\n"
                f"المتقدم: <@{application['user_id']}>\n"
                f"الحساب: {discord.utils.escape_markdown(application['username'])}\n"
                f"النموذج: {discord.utils.escape_markdown(form['name'])}"
            )[:4096],
            color=discord.Color.blurple(),
            timestamp=discord.utils.utcnow(),
        )
        for question in form["questions"]:
            value = str(application["answers"].get(question["key"]) or "—").strip()
            if len(value) > 1024:
                value = value[:1021] + "..."
            embed.add_field(name=question["label"][:256], value=value or "—", inline=False)
        if application.get("payment_reference") and len(embed.fields) < 25:
            payment = application["payment"]
            embed.add_field(name="دفع خارجي · يحتاج تحققاً", value=f"{payment['amount']} {payment['currency']}\nمرجع العملية: {discord.utils.escape_markdown(application['payment_reference'])}", inline=False)
        if application.get("assigned_reviewer_id") and len(embed.fields)<25:
            embed.add_field(name="المراجع المعين",value=f"<@{application['assigned_reviewer_id']}>",inline=False)
        embed.set_footer(text=f"AIGES Applications • Pending • ID {application['id']}")
        return embed

    async def review_application(
        self,
        interaction: discord.Interaction,
        application_id: int,
        decision: str,
        *, expected_revision=None,
    ) -> None:
        guild = interaction.guild
        member = interaction.user
        if decision not in {"approved", "rejected"}:
            raise ValueError("invalid_application_decision")
        if guild is None or not isinstance(member, discord.Member):
            return await interaction.response.send_message("لا يمكن تنفيذ المراجعة خارج السيرفر.", ephemeral=True)
        await interaction.response.defer(ephemeral=True, thinking=True)
        application = await get_community_application(guild.id, application_id)
        if not application:
            return await interaction.edit_original_response(content="الطلب غير موجود.")
        if not await may_review_application(guild,application,member):
            return await interaction.edit_original_response(content="المراجعة مخصصة لفريق الخدمة.")
        if decision == "approved" and application.get("latest_message_kind") == "request":
            return await interaction.edit_original_response(content="انتظر رد العضو على طلب المعلومات الإضافية.")
        if decision == "approved" and application.get("payment_reference") and not application.get("payment_confirmed_by"):
            return await interaction.edit_original_response(content="تحقق من استلام الدفع خارجياً واضغط تأكيد الدفع أولاً.")
        if application["status"] not in {"pending", "reviewing"}:
            return await interaction.edit_original_response(content="تمت مراجعة هذا الطلب مسبقاً.")

        review_options = {} if expected_revision is None else {"expected": expected_revision}
        if decision == "approved" and application["approvals_required"] > 1 and application["status"] == "pending":
            try:
                count, required = await register_approval_vote(guild.id, application_id, member.id, **review_options)
            except ApplicationStoreError as error:
                return await interaction.edit_original_response(content=str(error))
            if count < required:
                return await interaction.edit_original_response(content=f"تم تسجيل الموافقة. التقدم: {count}/{required}.")
            if expected_revision is not None:
                review_options["expected"] = (expected_revision[0], count)
        role = None
        target_member = None
        if decision == "approved" and application.get("accepted_role_id"):
            role = guild.get_role(int(application["accepted_role_id"]))
            bot_member = guild.me
            if (
                role is None or role.is_default() or role.managed or bot_member is None
                or not bot_member.guild_permissions.manage_roles or role >= bot_member.top_role
            ):
                return await interaction.edit_original_response(
                    content="تعذر القبول: رتبة القبول غير صالحة أو أعلى من رتبة AIGES أو تنقص البوت صلاحية إدارة الرتب."
                )
            if application.get("service_kind_snapshot") == "role_sale" and not safe_sale_role(role, bot_member):
                return await interaction.edit_original_response(content="رتبة البيع غير آمنة أو غير قابلة للإدارة.")
            if application.get("duration_days_snapshot") and not safe_subscription_role(role, bot_member):
                return await interaction.edit_original_response(content="رتبة الاشتراك غير مناسبة أو إدارية.")
            target_member = guild.get_member(int(application["user_id"]))
            if target_member is None:
                try:
                    target_member = await guild.fetch_member(int(application["user_id"]))
                except discord.NotFound:
                    return await interaction.edit_original_response(
                        content="غادر المتقدم السيرفر؛ لا يمكن منح رتبة القبول."
                    )
                except (discord.Forbidden, discord.HTTPException):
                    return await interaction.edit_original_response(
                        content="تعذر العثور على العضو للتحقق من إمكانية منح الرتبة."
                    )

        try:
            claimed = await begin_application_review(guild.id, application_id, member.id, **review_options)
        except ApplicationStoreError as error:
            return await interaction.edit_original_response(content=str(error))
        if not claimed:
            return await interaction.edit_original_response(
                content="هذا الطلب قيد المراجعة من مشرف آخر أو تمت مراجعته."
            )

        role_added = False
        try:
            if decision == "approved" and application.get("service_kind_snapshot") == "personal_role":
                role, target_member = await provision_personal_role(guild, application, member.id)
            if role is not None and target_member is not None and role not in target_member.roles:
                await target_member.add_roles(role, reason=f"AIGES application #{application_id} approved")
                role_added = True
            saved = await finish_application_review(guild.id, application_id, member.id, decision, role_added=role_added)
            if not saved:
                raise RuntimeError("application review state changed before finalization")
        except Exception:
            if role_added and target_member is not None and role is not None:
                try:
                    await target_member.remove_roles(role, reason=f"Rollback failed AIGES application #{application_id}")
                except (discord.Forbidden, discord.HTTPException):
                    logger.exception("Failed to roll back role after application review error")
            await abort_application_review(guild.id, application_id, member.id)
            logger.exception("Application review failed for application %s", application_id)
            return await interaction.edit_original_response(
                content="فشلت المراجعة ولم يُسجّل القرار. أعد المحاولة بعد التأكد من صلاحيات AIGES."
            )

        if decision == "approved":
            self.queue_service_delivery(guild.id, application_id)
        await interaction.edit_original_response(content=f"تم {'قبول' if decision == 'approved' else 'رفض'} الطلب #{application_id}.")
        event = "قبول الطلب" if decision == "approved" else "رفض الطلب"
        if decision=="rejected":
            await publish_service_event(guild, application, decision, event)
            await publish_service_event(guild, application, "operations", event)
        if interaction.message is not None:
            embed = interaction.message.embeds[0] if interaction.message.embeds else discord.Embed()
            embed.color = discord.Color.green() if decision == "approved" else discord.Color.red()
            status_text = "تم القبول" if decision == "approved" else "تم الرفض"
            embed.set_footer(text=f"AIGES Applications • {status_text} بواسطة {member} • ID {application_id}")
            try:
                await interaction.message.edit(embed=embed, view=None)
            except discord.HTTPException:
                logger.warning("Could not update reviewed application message %s", application_id)

        if decision == "rejected":
            try:
                applicant = target_member or guild.get_member(int(application["user_id"])) or await guild.fetch_member(int(application["user_id"]))
                await send_service_decision_dm(guild, application, applicant, decision)
            except (discord.Forbidden, discord.NotFound, discord.HTTPException):
                pass

    @app_commands.command(name="apply", description="مركز خدمات إيجوس")
    @app_commands.guild_only()
    @mark_manual_response
    async def apply(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True, thinking=True)
        forms = await get_application_forms(interaction.guild.id, enabled_only=True)
        catalog = ApplicationFormsView(
            forms, guild_id=interaction.guild.id, user_id=interaction.user.id,
        )
        await interaction.edit_original_response(embed=catalog.embed(), view=catalog)

    @app_commands.command(name="service_search", description="البحث عن خدمة")
    @app_commands.guild_only()
    @mark_manual_response
    async def service_search(self, interaction: discord.Interaction, query: str) -> None:
        await interaction.response.defer(ephemeral=True, thinking=True)
        search = query.strip().casefold()[:100]
        forms = await get_application_forms(interaction.guild_id, enabled_only=True)
        matches = [form for form in forms if search in " ".join([form["name"], form.get("description",""), form.get("service",{}).get("category","")]).casefold()]
        catalog = ApplicationFormsView(matches, guild_id=interaction.guild_id, user_id=interaction.user.id)
        await interaction.edit_original_response(embed=catalog.embed(), view=catalog)

    @app_commands.command(name="service_coupon", description="استخدام كوبون")
    @app_commands.guild_only()
    @mark_modal_callback
    async def service_coupon(self, interaction: discord.Interaction, service_id: int, coupon: str) -> None:
        started = time.perf_counter()
        form, blocked, draft = await get_service_checkout(interaction.guild_id, service_id, interaction.user.id)
        runtime_diagnostics.record_timing("services.checkout_read", (time.perf_counter() - started) * 1000.0)
        if not form or not form["enabled"] or form["service"]["availability"] != "open":
            return await interaction.response.send_message("الخدمة غير متاحة.", ephemeral=True)
        if blocked:
            return await interaction.response.send_message("لا يمكنك استخدام خدمات هذا السيرفر حالياً.", ephemeral=True)
        try:
            await open_service_submission(interaction, form, draft, coupon)
        finally:
            runtime_diagnostics.record_timing("services.checkout_response", (time.perf_counter() - started) * 1000.0)

    @app_commands.command(name="service_cancel", description="إلغاء طلب مجاني غير مراجع")
    @app_commands.guild_only()
    @mark_manual_response
    async def service_cancel(self, interaction: discord.Interaction, application_id: int) -> None:
        await interaction.response.defer(ephemeral=True, thinking=True)
        changed = await cancel_free_application(interaction.guild_id, application_id, interaction.user.id)
        await interaction.edit_original_response(content="تم إلغاء الطلب." if changed else "لا يمكن إلغاء هذا الطلب. تواصل مع الإدارة للطلبات المدفوعة أو قيد المراجعة.")
        if changed:
            app = await get_community_application(interaction.guild_id, application_id)
            await publish_service_event(interaction.guild, app, "operations", "إلغاء الطلب بواسطة العضو")

    @app_commands.command(name="service_appeal", description="الاعتراض على الرفض")
    @app_commands.guild_only()
    @mark_manual_response
    async def service_appeal(self, interaction: discord.Interaction, application_id: int, reason: str) -> None:
        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            changed = await submit_service_appeal(interaction.guild_id, application_id, interaction.user.id, reason)
        except ApplicationStoreError as error:
            return await interaction.edit_original_response(content=str(error))
        await interaction.edit_original_response(content="تم تسجيل اعتراضك." if changed else "هذا الطلب غير قابل للاعتراض أو سبق الاعتراض عليه.")
        if changed:
            app = await get_community_application(interaction.guild_id, application_id)
            await publish_service_event(interaction.guild, app, "operations", "اعتراض جديد")

    @app_commands.command(name="service_rate", description="تقييم الخدمة")
    @app_commands.guild_only()
    @mark_manual_response
    async def service_rate(self, interaction: discord.Interaction, application_id: int, stars: app_commands.Range[int, 1, 5], feedback: str = "") -> None:
        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            changed = await rate_service_experience(interaction.guild_id, application_id, interaction.user.id, stars, feedback)
        except ApplicationStoreError as error:
            return await interaction.edit_original_response(content=str(error))
        if not changed:
            return await interaction.edit_original_response(content="لا يمكنك تقييم هذا الطلب أو سبق تقييمه.")
        await interaction.edit_original_response(content="شكراً! تم حفظ تقييم تجربتك.")
        application = await get_community_application(interaction.guild_id, application_id)
        if application:
            await publish_service_event(interaction.guild, application, "customer_rating", "تقييم تجربة الخدمة", score=stars)
            await publish_service_event(interaction.guild, application, "operations", "تقييم تجربة الخدمة", score=stars)

    @app_commands.command(name="application_reply", description="الرد على الطلب")
    @app_commands.guild_only()
    @mark_manual_response
    async def application_reply(self, interaction: discord.Interaction, application_id: int, message: str) -> None:
        await self.submit_reply(interaction, application_id, message)

    async def submit_reply(self, interaction, application_id, message, prompt_id=None):
        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            changed = await add_application_message(interaction.guild_id, application_id, interaction.user.id, "reply", message, prompt_id=prompt_id)
        except ApplicationStoreError as error:
            return await interaction.edit_original_response(content=str(error))
        if not changed:
            return await interaction.edit_original_response(content="لا يوجد طلب معلومات مفتوح لك بهذا الرقم.")
        application = await get_community_application(interaction.guild_id, application_id)
        if application:
            channel = interaction.guild.get_channel(int(application.get("review_channel_id") or 0))
            if isinstance(channel, discord.TextChannel) and not channel.permissions_for(interaction.guild.default_role).view_channel:
                try:
                    await channel.send(f"وصل رد العضو على طلب #{application_id}. راجع سجل الرسائل في الداشبورد.",
                                       allowed_mentions=discord.AllowedMentions.none())
                except discord.HTTPException:
                    pass
        await interaction.edit_original_response(content="تم حفظ ردك وإتاحته لفريق المراجعة.")
        if application:
            await publish_service_event(interaction.guild, application, "operations", "رد العضو على طلب المعلومات")

    @app_commands.command(name="application_history", description="رسائل طلبك")
    @app_commands.guild_only()
    @mark_manual_response
    async def application_history(self, interaction: discord.Interaction, application_id: int) -> None:
        await interaction.response.defer(ephemeral=True, thinking=True)
        application = await get_community_application(interaction.guild_id, application_id)
        if not application or int(application["user_id"]) != interaction.user.id:
            return await interaction.edit_original_response(content="الطلب غير موجود.")
        messages = await list_application_messages(interaction.guild_id, application_id, user_id=interaction.user.id)
        from request_navigation import RequestActions
        actions = RequestActions(interaction.user.id, interaction.guild_id, application, messages)
        status = ApplicationFormsView.STATUS_LABELS.get(application["status"], "غير معروف")
        if application.get("cancelled_at"):
            status = "ملغى"
        card = discord.Embed(title=f"طلب #{application_id} · {status}", color=0x72DAC0,
                             description="آخر الرسائل" if messages else "لا توجد رسائل إضافية.")
        for msg in messages[-5:]:
            label = "الإدارة" if msg["kind"] == "request" else "ردك"
            card.add_field(name=label, value=discord.utils.escape_markdown(msg["body"])[:1024], inline=False)
        await interaction.edit_original_response(embed=card, view=actions if actions.children else None,
                                                  allowed_mentions=discord.AllowedMentions.none())
        for start in range(0, max(0, len(messages)-5), 3):
            older = messages[:-5][start:start+3]
            content = "\n\n".join(("الإدارة: " if m["kind"] == "request" else "ردك: ") + m["body"] for m in older)
            await interaction.followup.send("رسائل سابقة\n" + content, ephemeral=True, allowed_mentions=discord.AllowedMentions.none(), suppress_embeds=True)

    @app_commands.command(name="application_panel", description="نشر لوحة الخدمات")
    @app_commands.guild_only()
    @app_commands.checks.has_permissions(manage_guild=True)
    async def application_panel(self, interaction: discord.Interaction, channel: discord.TextChannel) -> None:
        if interaction.guild is None or channel.guild.id != interaction.guild.id:
            return await interaction.response.send_message("القناة غير صالحة.", ephemeral=True)
        if not channel.permissions_for(interaction.user).send_messages:
            return await interaction.response.send_message("لا تملك صلاحية الإرسال في القناة.", ephemeral=True)
        await interaction.response.defer(ephemeral=True, thinking=True)
        embed = build_catalog_panel_embed()
        try:
            await channel.send(embed=embed, view=ApplicationCatalogPanel(),
                               allowed_mentions=discord.AllowedMentions.none())
        except discord.HTTPException:
            return await interaction.edit_original_response(content="تعذر نشر اللوحة. تحقق من صلاحيات البوت.")
        await interaction.edit_original_response(content="تم نشر لوحة مركز الخدمات.")

    @app_commands.command(name="application_form_create", description="إنشاء نموذج تقديم")
    @app_commands.guild_only()
    @app_commands.checks.has_permissions(manage_guild=True)
    async def application_form_create(
        self,
        interaction: discord.Interaction,
        name: str,
        description: str,
        review_channel: discord.TextChannel,
        accepted_role: discord.Role | None = None,
        cooldown_hours: app_commands.Range[int, 0, 720] = 72,
    ) -> None:
        bot_member = interaction.guild.me
        if bot_member is None:
            return await interaction.response.send_message("تعذر التحقق من صلاحيات AIGES.", ephemeral=True)
        if review_channel.permissions_for(interaction.guild.default_role).view_channel:
            return await interaction.response.send_message(
                "قناة المراجعة ظاهرة للجميع. اجعلها خاصة بفريق الإدارة قبل إنشاء النموذج لحماية إجابات المتقدمين.",
                ephemeral=True,
            )
        channel_permissions = review_channel.permissions_for(bot_member)
        if not (
            channel_permissions.view_channel
            and channel_permissions.send_messages
            and channel_permissions.embed_links
        ):
            return await interaction.response.send_message(
                "يحتاج AIGES إلى صلاحيات عرض القناة وإرسال الرسائل وإرفاق Embed داخل قناة المراجعة.",
                ephemeral=True,
            )
        if accepted_role is not None and (
            accepted_role.is_default() or accepted_role.managed
            or not bot_member.guild_permissions.manage_roles
            or accepted_role >= bot_member.top_role
        ):
            return await interaction.response.send_message(
                "رتبة القبول غير قابلة للإدارة بواسطة AIGES. ارفع رتبة البوت فوقها وامنحه Manage Roles.",
                ephemeral=True,
            )
        # P1 already collected the questions on its private confirmation modal.
        # All permissions, role and channel checks above run at submit time.
        form = getattr(interaction, "p1_submitted_form", None)
        if isinstance(form, ApplicationQuestionBuilderModal):
            return await form.save_questions(interaction)
        await interaction.response.send_modal(
            ApplicationQuestionBuilderModal(
                str(name), str(description), review_channel.id,
                accepted_role.id if accepted_role else None, cooldown_hours,
            )
        )

    @app_commands.command(name="application_forms", description="إدارة النماذج")
    @app_commands.guild_only()
    @app_commands.checks.has_permissions(manage_guild=True)
    async def application_forms(self, interaction: discord.Interaction) -> None:
        forms = await get_application_forms(interaction.guild.id)
        if not forms:
            return await interaction.response.send_message("لا توجد نماذج بعد.", ephemeral=True)
        lines = [
            f"#{form['id']}  {discord.utils.escape_markdown(form['name'])} — "
            f"{'مفعّل' if form['enabled'] else 'متوقف'} — الأسئلة: {len(form['questions'])}"
            for form in forms[:20]
        ]
        await interaction.response.send_message("نماذج التقديم\n" + "\n".join(lines), ephemeral=True)

    @app_commands.command(name="application_form_toggle", description="تفعيل أو إيقاف نموذج")
    @app_commands.guild_only()
    @app_commands.checks.has_permissions(manage_guild=True)
    async def application_form_toggle(
        self,
        interaction: discord.Interaction,
        form_id: int,
        enabled: bool,
    ) -> None:
        changed = await set_application_form_enabled(interaction.guild.id, form_id, enabled,actor_id=interaction.user.id)
        if not changed:
            return await interaction.response.send_message("النموذج غير موجود.", ephemeral=True)
        await interaction.response.send_message(
            f"تم {'تفعيل' if enabled else 'إيقاف'} النموذج #{form_id}.",
            ephemeral=True,
        )

    @app_commands.command(name="application_view", description="عرض الطلب ومراجعته")
    @app_commands.guild_only()
    async def application_view(self, interaction: discord.Interaction, application_id: int) -> None:
        application = await get_community_application(interaction.guild.id, application_id)
        if not application:
            return await interaction.response.send_message("لم يتم العثور على هذا الطلب.", ephemeral=True)
        if not await may_review_application(interaction.guild,application,interaction.user):
            return await interaction.response.send_message("المراجعة مخصصة لفريق الخدمة.",ephemeral=True)
        form = {"name": application["form_name"], "questions": application["questions"]}
        embed = self.build_application_embed(form, application)
        if application["status"] == "pending":
            view = ApplicationReviewView(application_id)
            message = "طلب محفوظ. يمكنك مراجعته من هنا:"
        else:
            view = None
            message = f"حالة هذا الطلب: {application['status']}."
        await interaction.response.send_message(
            content=message,
            embed=embed,
            view=view,
            ephemeral=True,
            allowed_mentions=discord.AllowedMentions.none(),
        )

    @app_commands.command(name="applications_export", description="تصدير الطلبات CSV")
    @app_commands.guild_only()
    @app_commands.checks.has_permissions(manage_guild=True)
    @app_commands.choices(status=[
        app_commands.Choice(name="كل الطلبات", value="all"),
        app_commands.Choice(name="معلقة", value="pending"),
        app_commands.Choice(name="قيد المراجعة", value="reviewing"),
        app_commands.Choice(name="مقبولة", value="approved"),
        app_commands.Choice(name="مرفوضة", value="rejected"),
    ])
    async def applications_export(
        self,
        interaction: discord.Interaction,
        status: app_commands.Choice[str],
    ) -> None:
        await interaction.response.defer(ephemeral=True, thinking=True)
        summaries = await list_community_applications(interaction.guild.id, status.value, 100)
        if not summaries:
            return await interaction.edit_original_response(content="لا توجد طلبات ضمن الحالة المحددة.")
        details = []
        for item in summaries:
            detail = await get_community_application(interaction.guild.id, int(item["id"]))
            if detail is not None and await may_review_application(interaction.guild,detail,interaction.user):
                details.append(detail)
        question_columns: list[str] = []
        for item in details:
            for question in item["questions"]:
                label = str(question["label"])
                if label not in question_columns:
                    question_columns.append(label)
        output = io.StringIO(newline="")
        writer = csv.writer(output)
        writer.writerow([
            "application_id", "form_name", "user_id", "username", "status",
            "created_at", "reviewed_by", "reviewed_at", "review_note",
            *question_columns,
        ])
        for item in details:
            labels = {
                question["key"]: str(question["label"])
                for question in item["questions"]
            }
            answers_by_label = {
                labels.get(key, key): value
                for key, value in item["answers"].items()
            }
            writer.writerow([
                item["id"], item["form_name"], item["user_id"], item["username"],
                item["status"], item["created_at"], item.get("reviewed_by") or "",
                item.get("reviewed_at") or "", item.get("review_note") or "",
                *[answers_by_label.get(label, "") for label in question_columns],
            ])
        def safe_csv_cell(value: Any) -> str:
            text = "" if value is None else str(value)
            if text.lstrip(" \t\r\n")[:1] in {"=", "+", "-", "@"}:
                return "'" + text
            return text

        # Escape exported cells to avoid spreadsheet formula injection.
        safe_output = io.StringIO(newline="")
        safe_writer = csv.writer(safe_output)
        for row in csv.reader(io.StringIO(output.getvalue())):
            safe_writer.writerow([safe_csv_cell(cell) for cell in row])
        payload = safe_output.getvalue().encode("utf-8-sig")
        attachment = discord.File(
            io.BytesIO(payload),
            filename=f"aiges-applications-{interaction.guild.id}-{status.value}.csv",
        )
        await interaction.edit_original_response(
            content=f"تم تصدير {len(details)} طلباً. يحتوي الملف على بيانات المتقدمين وإجاباتهم؛ احفظه في مكان آمن.",
            attachments=[attachment],
        )

    @app_commands.command(name="applications_pending", description="الطلبات المعلقة")
    @app_commands.guild_only()
    @app_commands.checks.has_permissions(manage_guild=True)
    async def applications_pending(self, interaction: discord.Interaction) -> None:
        items = await list_community_applications(interaction.guild.id, "pending", 15)
        items = [item for item in items if await may_review_application(interaction.guild,await get_community_application(interaction.guild.id,item["id"]),interaction.user)]
        if not items:
            return await interaction.response.send_message("لا توجد طلبات معلقة.", ephemeral=True)
        lines = [
            f"#{item['id']} — {discord.utils.escape_markdown(item['username'])} — "
            f"{discord.utils.escape_markdown(item['form_name'])} — {item['created_at']}"
            for item in items
        ]
        await interaction.response.send_message(
            "طلبات التقديم المعلقة\n" + "\n".join(lines),
            ephemeral=True,
        )


async def setup(bot: commands.Bot) -> None:
    await ensure_community_application_schema()
    for item in await get_recoverable_application_reviews():
        try:
            bot.add_view(ApplicationReviewView(int(item["id"])))
        except (TypeError, ValueError):
            logger.warning("Skipped invalid persisted application review view: %s", item)
    bot.add_view(ApplicationCatalogPanel())
    await bot.add_cog(Applications(bot))
