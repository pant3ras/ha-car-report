"""Config and options flow: add a car, change its reminder settings."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers.selector import (
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
)

from .const import (
    CONF_CURRENCY,
    CONF_DISTANCE_UNIT,
    CONF_LEAD_DAYS,
    CONF_NAME,
    CONF_NOTIFY_SERVICE,
    CONF_VEHICLE_TYPE,
    DEFAULT_CURRENCY,
    DEFAULT_DISTANCE_UNIT,
    DEFAULT_LEAD_DAYS,
    DOMAIN,
    UNIT_KM,
    UNIT_MI,
    VEHICLE_TYPES,
)


def parse_lead_days(text: str) -> list[int] | None:
    """'30, 14, 7' -> [30, 14, 7]. None when invalid."""
    try:
        values = sorted({int(part.strip()) for part in text.split(",") if part.strip()}, reverse=True)
    except ValueError:
        return None
    if not values or any(v < 0 or v > 365 for v in values):
        return None
    return values


def _lead_text(values: list[int]) -> str:
    return ", ".join(str(v) for v in values)


def _notify_options(hass) -> list[str]:
    services = hass.services.async_services().get("notify", {})
    return sorted(name for name in services if name not in ("send_message", "persistent_notification"))


def _settings_schema(hass, defaults: dict[str, Any], include_identity: bool) -> vol.Schema:
    fields: dict[Any, Any] = {}
    if include_identity:
        fields[vol.Required(CONF_NAME, default=defaults.get(CONF_NAME, ""))] = TextSelector()
        fields[vol.Required(CONF_VEHICLE_TYPE, default=defaults.get(CONF_VEHICLE_TYPE, VEHICLE_TYPES[0]))] = (
            SelectSelector(
                SelectSelectorConfig(
                    options=VEHICLE_TYPES,
                    translation_key="vehicle_type",
                    mode=SelectSelectorMode.DROPDOWN,
                )
            )
        )
    fields[vol.Required(CONF_DISTANCE_UNIT, default=defaults.get(CONF_DISTANCE_UNIT, DEFAULT_DISTANCE_UNIT))] = (
        SelectSelector(
            SelectSelectorConfig(
                options=[UNIT_KM, UNIT_MI],
                translation_key="distance_unit",
                mode=SelectSelectorMode.DROPDOWN,
            )
        )
    )
    fields[vol.Required(CONF_CURRENCY, default=defaults.get(CONF_CURRENCY, DEFAULT_CURRENCY))] = TextSelector()
    fields[vol.Optional(CONF_NOTIFY_SERVICE, default=defaults.get(CONF_NOTIFY_SERVICE, ""))] = SelectSelector(
        SelectSelectorConfig(
            options=_notify_options(hass),
            custom_value=True,
            mode=SelectSelectorMode.DROPDOWN,
        )
    )
    lead_default = defaults.get(CONF_LEAD_DAYS, DEFAULT_LEAD_DAYS)
    if isinstance(lead_default, list):  # stored value; the form text is kept as typed
        lead_default = _lead_text(lead_default)
    fields[vol.Required(CONF_LEAD_DAYS, default=lead_default)] = TextSelector()
    return vol.Schema(fields)


def _validate(hass, user_input: dict[str, Any]) -> tuple[dict[str, str], list[int] | None]:
    errors: dict[str, str] = {}
    lead = parse_lead_days(user_input[CONF_LEAD_DAYS])
    if lead is None:
        errors[CONF_LEAD_DAYS] = "invalid_lead_days"
    notify = user_input.get(CONF_NOTIFY_SERVICE, "")
    if notify and notify not in _notify_options(hass):
        errors[CONF_NOTIFY_SERVICE] = "notify_not_found"
    return errors, lead


class CarReportConfigFlow(ConfigFlow, domain=DOMAIN):
    """Adds one car. Add again for each car."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            errors, lead = _validate(self.hass, user_input)
            if not errors:
                await self.async_set_unique_id(None)
                return self.async_create_entry(
                    title=user_input[CONF_NAME],
                    data={
                        CONF_NAME: user_input[CONF_NAME].strip(),
                        CONF_VEHICLE_TYPE: user_input[CONF_VEHICLE_TYPE],
                        CONF_DISTANCE_UNIT: user_input[CONF_DISTANCE_UNIT],
                        CONF_CURRENCY: user_input[CONF_CURRENCY].strip().upper(),
                    },
                    options={
                        CONF_NOTIFY_SERVICE: user_input.get(CONF_NOTIFY_SERVICE, ""),
                        CONF_LEAD_DAYS: lead,
                    },
                )

        defaults = user_input or {}
        return self.async_show_form(
            step_id="user",
            data_schema=_settings_schema(self.hass, defaults, include_identity=True),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return CarReportOptionsFlow()


class CarReportOptionsFlow(OptionsFlow):
    """Change distance unit, currency, notify service and reminder lead times."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        current = {**self.config_entry.data, **self.config_entry.options}

        if user_input is not None:
            errors, lead = _validate(self.hass, user_input)
            if not errors:
                return self.async_create_entry(
                    title="",
                    data={
                        CONF_NOTIFY_SERVICE: user_input.get(CONF_NOTIFY_SERVICE, ""),
                        CONF_LEAD_DAYS: lead,
                        CONF_CURRENCY: user_input[CONF_CURRENCY].strip().upper(),
                        CONF_DISTANCE_UNIT: user_input[CONF_DISTANCE_UNIT],
                    },
                )

        defaults = {**current, **(user_input or {})}
        return self.async_show_form(
            step_id="init",
            data_schema=_settings_schema(self.hass, defaults, include_identity=False),
            errors=errors,
        )
