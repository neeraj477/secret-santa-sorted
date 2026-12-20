import React, { useEffect, useRef, useState } from "react";
import ContentLayout from "@cloudscape-design/components/content-layout";
import Header from "@cloudscape-design/components/header";
import Container from "@cloudscape-design/components/container";
import SpaceBetween from "@cloudscape-design/components/space-between";
import Grid from "@cloudscape-design/components/grid";
import FormField from "@cloudscape-design/components/form-field";
import Input from "@cloudscape-design/components/input";
import Textarea from "@cloudscape-design/components/textarea";
import Button from "@cloudscape-design/components/button";
import Box from "@cloudscape-design/components/box";
import KeyValuePairs from "@cloudscape-design/components/key-value-pairs";
import StatusIndicator from "@cloudscape-design/components/status-indicator";
import Alert from "@cloudscape-design/components/alert";
import Badge from "@cloudscape-design/components/badge";
import { api, lines, newKey, niceDate, remember, rupees, setTitle, usePoll } from "../api.js";
import { CopyLink, ErrorState, Loading, useAsync } from "../ui.jsx";
import { Burst, SnowCap } from "../winter.jsx";

function Answer({ q, onAnswer }) {
  const [v, setV] = useState("");
  return (
    <Box padding={{ vertical: "s" }}>
      <Box variant="strong">{q.text}</Box>
      {q.answer ? (
        <Box color="text-body-secondary">You answered: {q.answer}</Box>
      ) : (
        <form onSubmit={(e) => { e.preventDefault(); if (v.trim()) onAnswer(q.id, v); }}>
          <div style={{ display: "flex", gap: 8, marginTop: 6 }}>
            <div style={{ flex: 1 }}><Input value={v} onChange={({ detail }) => setV(detail.value)} placeholder="Your answer" /></div>
            <Button formAction="submit">Reply</Button>
          </div>
        </form>
      )}
    </Box>
  );
}

function Delivery({ gf }) {
  const days = gf.daysLeft;
  switch (gf.delivery) {
    case "same_city":
      return <StatusIndicator type="success">Same city: hand it over</StatusIndicator>;
    case "post_by":
      return <StatusIndicator type="info">Post by {niceDate(gf.shipBy)}</StatusIndicator>;
    case "late":
      return (
        <StatusIndicator type="warning">
          {days === 0 ? "It's today: send a digital gift" : `${days} day${days === 1 ? "" : "s"} left: send express`}
        </StatusIndicator>
      );
    case "over":
      return <StatusIndicator type="stopped">The exchange date has passed</StatusIndicator>;
    default:
      return <StatusIndicator type="pending">City unknown: ask them below</StatusIndicator>;
  }
}

export default function Me({ gid, token, notify, setCrumb }) {
  const auth = { token };
  const [state, , setData] = useAsync(() => api("GET", `/groups/${gid}/me`, null, auth), [gid, token]);
  const askKey = useRef(newKey());
  const [ask, setAsk] = useState("");
  const [edit, setEdit] = useState(null);
  const [busy, setBusy] = useState("");
  const d = state.data;
  useEffect(() => {
    if (d) {
      remember(gid, { name: d.group.name, me: token });
      setCrumb([{ text: d.group.name, href: location.hash }, { text: "My page", href: location.hash }]);
      setTitle(`${d.me.name} · ${d.group.name}`);
    }
  }, [d?.group?.name]);
  // Waiting for the draw, or for an answer from your person: refresh in the background.
  const waiting = !!d && (!d.giftee || d.askedByMe.some((x) => !x.answer));
  usePoll(() => api("GET", `/groups/${gid}/me`, null, auth).then(setData, () => {}), 20000, waiting && !busy, [gid, token, busy]);

  if (state.loading) return <Loading />;
  if (state.error) return <ErrorState message={state.error.message} />;

  const post = async (key, path, body, ok, idem) => {
    setBusy(key);
    try {
      setData(await api("POST", `/groups/${gid}/me/${path}`, body, { ...auth, key: idem }));
      if (ok) notify("success", ok);
      return true;
    } catch (e) {
      notify("error", e.message);
      return false;
    } finally {
      setBusy("");
    }
  };

  const gf = d.giftee;
  const e = edit || { city: d.me.city, wishlist: d.me.wishlist.join("\n") };

  return (
    <ContentLayout
      header={
        <Header variant="h1" description={`${d.group.name} · Budget ${rupees(d.group.budget)} · Exchange on ${niceDate(d.group.date)}`}>
          Hi {d.me.name}
        </Header>
      }
    >
      <SpaceBetween size="l">
        {d.notice && (
          <Alert type="warning" header="Your match has changed" dismissible onDismiss={() => post("n", "update", { dismissNotice: true })}>
            {d.notice}
          </Alert>
        )}
        <Grid gridDefinition={[{ colspan: { default: 12, m: 7 } }, { colspan: { default: 12, m: 5 } }]}>
          <SpaceBetween size="l">
            {gf ? (
              <>
                <SnowCap holly><Container header={<Header variant="h2" description="Only you can see this.">You're the Secret Santa for</Header>}>
                  <SpaceBetween size="l">
                    <div className="ss-reveal">
                      <Burst />
                      <span className="ss-reveal-gift" aria-hidden="true">🎁</span>
                      <span className="ss-reveal-name">{gf.name}</span>
                    </div>
                    <KeyValuePairs
                      columns={3}
                      items={[
                        { label: "Lives in", value: gf.city || "-" },
                        { label: "Budget", value: rupees(d.group.budget) },
                        {
                          label: "Delivery",
                          value: <Delivery gf={gf} />,
                        },
                      ]}
                    />
                  </SpaceBetween>
                </Container></SnowCap>
                <div className="ss-fade-2"><Container header={<Header variant="h2" counter={`(${gf.wishlist.length})`}>{gf.name}'s wishlist</Header>}>
                  {gf.wishlist.length ? (
                    <SpaceBetween direction="horizontal" size="xs">
                      {gf.wishlist.map((w, i) => <Badge key={i} color={i % 2 ? "green" : "red"}>🎁 {w}</Badge>)}
                    </SpaceBetween>
                  ) : (
                    <Box color="text-body-secondary">Nothing yet. Ask them something below, anonymously.</Box>
                  )}
                </Container></div>
                <Container header={<Header variant="h2" description="They'll see the question, but never who asked.">Ask {gf.name} anonymously</Header>}>
                  <SpaceBetween size="m">
                    <form onSubmit={async (ev) => { ev.preventDefault(); if (ask.trim() && (await post("ask", "ask", { text: ask }, "Question sent anonymously.", askKey.current))) { setAsk(""); askKey.current = newKey(); } }}>
                      <div style={{ display: "flex", gap: 8 }}>
                        <div style={{ flex: 1 }}><Input value={ask} onChange={({ detail }) => { askKey.current = newKey(); setAsk(detail.value); }} placeholder="Tea or coffee? What's your size?" /></div>
                        <Button variant="primary" loading={busy === "ask"} formAction="submit">Ask</Button>
                      </div>
                    </form>
                    {d.askedByMe.map((x) => (
                      <Box key={x.id}>
                        <Box variant="strong">{x.text}</Box>
                        {x.answer ? <StatusIndicator type="success">{gf.name}: {x.answer}</StatusIndicator> : <StatusIndicator type="pending">Waiting for an answer</StatusIndicator>}
                      </Box>
                    ))}
                  </SpaceBetween>
                </Container>
              </>
            ) : (
              <Container header={<Header variant="h2">Waiting for the draw</Header>}>
                <SpaceBetween size="s">
                  <StatusIndicator type="pending">{d.group.members.length} people have joined so far</StatusIndicator>
                  <Box variant="p">Come back to this page once the organiser draws names. Bookmark it, since it's your private link.</Box>
                </SpaceBetween>
              </Container>
            )}
          </SpaceBetween>

          <SpaceBetween size="l">
            {d.askedOfMe.length > 0 && (
              <Container header={<Header variant="h2" counter={`(${d.askedOfMe.length})`}>Your Santa asked</Header>}>
                {d.askedOfMe.map((x) => (
                  <Answer key={x.id} q={x} onAnswer={(id, text) => post("ans", "answer", { id, text }, "Reply sent.")} />
                ))}
              </Container>
            )}
            <Container header={<Header variant="h2" description="Your Santa sees this.">Your details</Header>}>
              <SpaceBetween size="m">
                <FormField label="City"><Input value={e.city} onChange={({ detail }) => setEdit({ ...e, city: detail.value })} /></FormField>
                <FormField label="Wishlist" description="One idea per line."><Textarea rows={4} value={e.wishlist} onChange={({ detail }) => setEdit({ ...e, wishlist: detail.value })} /></FormField>
                <Button disabled={!edit} loading={busy === "save"} onClick={async () => { if (await post("save", "update", { city: e.city, wishlist: lines(e.wishlist) }, "Saved.")) setEdit(null); }}>Save</Button>
              </SpaceBetween>
            </Container>
            <Container header={<Header variant="h2">Your private link</Header>}>
              <CopyLink url={location.href} />
            </Container>
          </SpaceBetween>
        </Grid>
      </SpaceBetween>
    </ContentLayout>
  );
}
