"""D-047 and D-048: the ops and pilot config in the repo keeps its promises.

The alarm is the one the brief asks for, the ops services listen on localhost only, the pilot host
opens 80 and 443 and nothing else, and the CloudWatch alarm matches the Prometheus one.
"""

from __future__ import annotations

import json
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


class _CloudFormationLoader(yaml.SafeLoader):
    """A safe loader that reads any !Tag as the plain value under it."""


_CloudFormationLoader.add_multi_constructor("!", lambda loader, suffix, node: (
    loader.construct_scalar(node) if isinstance(node, yaml.ScalarNode)
    else loader.construct_sequence(node) if isinstance(node, yaml.SequenceNode)
    else loader.construct_mapping(node)))


def load(path: str) -> dict:
    """YAML with compose's (!override, !reset) and CloudFormation's (!Ref, !Sub) tags read as plain values."""
    return yaml.load((ROOT / path).read_text(encoding="utf-8"), Loader=_CloudFormationLoader)


def test_the_alarm_is_error_rate_over_5_percent_for_2_minutes() -> None:
    rules = {r.get("alert") or r.get("record"): r for g in load("ops/prometheus/alerts.yml")["groups"]
             for r in g["rules"]}
    alarm = rules["ClaimSenseErrorRateHigh"]
    assert alarm["expr"] == "claimsense:error_ratio:rate5m > 0.05" and alarm["for"] == "2m"
    errors = rules["claimsense:recommendation_errors:rate5m"]["expr"]
    assert 'status=~"5.."' in errors and 'source="deterministic_fallback"' in errors
    assert "[5m]" in rules["claimsense:recommendation_requests:rate5m"]["expr"]


def test_prometheus_scrapes_both_services() -> None:
    jobs = {j["job_name"]: j["static_configs"][0]["targets"] for j in load("ops/prometheus/prometheus.yml")["scrape_configs"]}
    assert jobs == {"copilot": ["copilot:8000"], "door": ["door:8010"]}


def test_the_dashboard_has_the_three_required_signals_and_the_alarm() -> None:
    dashboard = json.loads((ROOT / "ops/grafana/dashboards/claimsense.json").read_text(encoding="utf-8"))
    exprs = " ".join(t["expr"] for p in dashboard["panels"] for t in p["targets"])
    titles = {p["title"] for p in dashboard["panels"]}
    assert {"Error rate (5 min)", "Call volume (per min)", "p95 latency (5 min)", "Alarm: ClaimSenseErrorRateHigh",
            "Denials and other outcomes"} <= titles
    assert "claimsense:error_ratio:rate5m" in exprs and "histogram_quantile(0.95" in exprs
    assert 'ALERTS{alertname="ClaimSenseErrorRateHigh"' in exprs


def test_the_ops_services_listen_on_localhost_only() -> None:
    services = load("docker-compose.yml")["services"]
    for name in ("prometheus", "alertmanager", "grafana"):
        assert services[name]["profiles"] == ["ops"]
        assert all(p.startswith("127.0.0.1:") for p in services[name]["ports"]), name
    published = {n for n, s in services.items() if s.get("ports")}
    assert published == {"copilot", "prometheus", "alertmanager", "grafana"}


def test_on_the_host_only_caddy_listens_publicly() -> None:
    cloud = load("deploy/aws/compose.cloud.yml")["services"]
    assert cloud["caddy"]["ports"] == ["80:80", "443:443"]
    assert cloud["copilot"]["ports"] == ["127.0.0.1:8000:8000"]
    caddyfile = (ROOT / "deploy/aws/Caddyfile").read_text(encoding="utf-8")
    assert "respond @metrics 404" in caddyfile and "hodlntrade" not in caddyfile


def test_the_pilot_opens_80_and_443_and_never_22() -> None:
    template = load("deploy/aws/claimsense-pilot.yaml")
    resources = template["Resources"]
    ingress = resources["WebSecurityGroup"]["Properties"]["SecurityGroupIngress"]
    assert sorted((r["FromPort"], r["ToPort"]) for r in ingress) == [(80, 80), (443, 443)]
    assert not any(r.get("KeyName") for r in resources.values() if isinstance(r, dict) and "KeyName" in r)
    assert "KeyName" not in resources["Host"]["Properties"], "no SSH key: SSM only"
    metadata = resources["HostTemplate"]["Properties"]["LaunchTemplateData"]["MetadataOptions"]
    assert metadata["HttpTokens"] == "required" and metadata["HttpPutResponseHopLimit"] == 1
    assert template["Parameters"]["AlarmEmail"]["NoEcho"] is True and "Default" not in template["Parameters"]["AlarmEmail"]


def test_the_cloudwatch_alarm_matches_the_prometheus_one() -> None:
    template = load("deploy/aws/claimsense-pilot.yaml")
    alarm = template["Resources"]["ErrorRateAlarm"]["Properties"]
    assert (alarm["Namespace"], alarm["MetricName"], alarm["Threshold"], alarm["Period"], alarm["EvaluationPeriods"],
            alarm["DatapointsToAlarm"], alarm["ComparisonOperator"], alarm["TreatMissingData"]) == \
           ("ClaimSense", "ErrorRate5m", 5, 60, 2, 2, "GreaterThanThreshold", "notBreaching")
    assert alarm["AlarmActions"] and alarm["OKActions"]


def test_the_pinned_release_is_a_digest_listed_as_good() -> None:
    line = (ROOT / "deploy/release.env").read_text(encoding="utf-8")
    image = next(l.split("=", 1)[1].strip() for l in line.splitlines() if l.startswith("CLAIMSENSE_IMAGE="))
    assert "@sha256:" in image and image.split("@")[1].split(":")[1] in (ROOT / "deploy/releases.md").read_text()


def test_no_account_id_or_email_in_the_deploy_files() -> None:
    import re
    for path in [*(ROOT / "deploy").rglob("*"), *(ROOT / "ops").rglob("*")]:
        if path.is_file() and "__pycache__" not in path.parts:
            text = path.read_text(encoding="utf-8")
            assert not re.search(r"(?<![0-9a-f])\d{12}(?![0-9a-f])", text), f"12-digit number in {path}"
            emails = set(re.findall(r"[\w.+-]+@[\w-]+\.(?:com|net|org|io)\b", text)) - {"you@example.com"}
            assert not emails, f"email address in {path}"


def test_the_alarm_topic_uses_a_key_cloudwatch_may_use() -> None:
    """D-050: with the AWS-managed alias/aws/sns key, every alarm email failed (CloudWatch can't use it)."""
    resources = load("deploy/aws/claimsense-pilot.yaml")["Resources"]
    assert resources["AlarmTopic"]["Properties"]["KmsMasterKeyId"] != "alias/aws/sns"
    key = resources["AlarmKey"]
    assert key["Type"] == "AWS::KMS::Key" and key["DeletionPolicy"] == "Delete"
    assert key["Properties"]["EnableKeyRotation"] is True and key["Properties"]["PendingWindowInDays"] == 7
    cloudwatch = [s for s in key["Properties"]["KeyPolicy"]["Statement"]
                  if s["Principal"].get("Service") == "cloudwatch.amazonaws.com"]
    assert cloudwatch and set(cloudwatch[0]["Action"]) == {"kms:Decrypt", "kms:GenerateDataKey*"}
    teardown = (ROOT / "deploy/aws/aws_down.ps1").read_text(encoding="utf-8")
    assert "AlarmKeyId" in teardown and "schedule-key-deletion" in teardown


def test_the_publisher_runs_on_the_minute() -> None:
    timer = [l for l in (ROOT / "deploy/aws/host/claimsense-cw.timer").read_text(encoding="utf-8").splitlines()
             if not l.startswith("#")]
    assert "OnCalendar=*-*-* *:*:00" in timer and not any(l.startswith("OnUnitActiveSec") for l in timer)
    assert "claimsense-cw.timer" in (ROOT / "deploy/aws/host/deploy.sh").read_text(encoding="utf-8")


def test_the_pilot_deploys_only_what_main_ci_built() -> None:
    """D-051: the drill's bad image reached the host because the deploy script took any digest."""
    deploy = (ROOT / "deploy/aws/aws_deploy.ps1").read_text(encoding="utf-8")
    common = (ROOT / "deploy/aws/_common.ps1").read_text(encoding="utf-8")
    assert deploy.index("Assert-VettedRelease") < deploy.index("Set-PilotParameter '/claimsense/release'")
    assert "--branch main" in common and "conclusion -eq 'success'" in common
    assert "/claimsense/unvetted-deploy" in common
