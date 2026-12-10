import React, { useEffect, useState } from "react";
import { api } from "../api.js";
import { useApp } from "../context.js";
import { DetailStatus } from "../components/FamilyRelated.jsx";
import { SegmentCard, SegmentEditor } from "../components/travel.jsx";
import { useLoad } from "../components/ui.jsx";

export default function SegmentDetail({ param, query }) {
  const { t, lang, refreshDash } = useApp();
  const { data, error, reload } = useLoad(() => param ? api.call("segment_get", { segment: param }) : null, [param]);
  const [editing, setEditing] = useState(false);
  const fromFamily = query?.get("from") === "family";
  const departureFocus = query?.get("panel") === "departure-plan";
  useEffect(() => {
    if (!data?.trip) return;
    const params = new URLSearchParams({ segment: data.segment.id });
    if (fromFamily) params.set("from", "family");
    if (departureFocus) params.set("panel", "departure-plan");
    window.location.replace("#/viaje/" + encodeURIComponent(data.trip.id) + "?" + params);
  }, [data, fromFamily, departureFocus]);

  if (!data || data.trip) return <DetailStatus error={error} missing={!param} lang={lang} back="#/viajes" reload={reload} />;
  return <div className="space-y-4">
    <a className="btn btn-sm" href="#/viajes">{t("trip_back")}</a>
    <SegmentCard s={data.segment} arrived={fromFamily} departureFocus={departureFocus} onEdit={() => setEditing(true)} onChanged={reload} />
    {editing && <SegmentEditor segment={data.segment} trips={[]} onClose={() => setEditing(false)}
      onSaved={() => { reload(); refreshDash(); }} />}
  </div>;
}
