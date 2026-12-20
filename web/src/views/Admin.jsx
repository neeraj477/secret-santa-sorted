import React, { useEffect, useState } from "react";
import ContentLayout from "@cloudscape-design/components/content-layout";
import Header from "@cloudscape-design/components/header";
import Container from "@cloudscape-design/components/container";
import SpaceBetween from "@cloudscape-design/components/space-between";
import Grid from "@cloudscape-design/components/grid";
import FormField from "@cloudscape-design/components/form-field";
import Button from "@cloudscape-design/components/button";
import Box from "@cloudscape-design/components/box";
import KeyValuePairs from "@cloudscape-design/components/key-value-pairs";
import StatusIndicator from "@cloudscape-design/components/status-indicator";
import Table from "@cloudscape-design/components/table";
import Select from "@cloudscape-design/components/select";
import Modal from "@cloudscape-design/components/modal";
import Alert from "@cloudscape-design/components/alert";
import ColumnLayout from "@cloudscape-design/components/column-layout";
import { api, base, myGroups, niceDate, rupees, setTitle, usePoll } from "../api.js";
import { CopyLink, ErrorState, Loading, useAsync } from "../ui.jsx";
import { SnowCap } from "../winter.jsx";

const ago = (t) => {
  const s = Math.max(0, Math.round(Date.now() / 1000 - t));
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.round(s / 60)} min ago`;
  if (s < 86400) return `${Math.round(s / 3600)} h ago`;
  return `${Math.round(s / 86400)} d ago`;
};

export default function Admin({ gid, token, notify, setCrumb }) {
  const auth = { token };
  const [state, , setData] = useAsync(() => api("GET", `/groups/${gid}/admin`, null, auth), [gid, token]);
  const [a, setA] = useState(null);
  const [b, setB] = useState(null);
  const [busy, setBusy] = useState("");
  const [drawError, setDrawError] = useState("");
  const [confirmDraw, setConfirmDraw] = useState(false);
  const [removing, setRemoving] = useState(null);
  const g = state.data;
  const mine = myGroups()[gid] || {};
  useEffect(() => { if (g) { setCrumb([{ text: g.name, href: location.hash }, { text: "Organise", href: location.hash }]); setTitle(`Organise ${g.name}`); } }, [g?.name]);
  // New people join from their own phones: refresh the list until names are drawn.
  usePoll(() => api("GET", `/groups/${gid}/admin`, null, auth).then(setData, () => {}), 15000, !!g && !g.drawn && !busy, [gid, token, busy]);

  if (state.loading) return <Loading />;
  if (state.error) return <ErrorState message={state.error.message} />;

  const run = async (key, path, body, ok) => {
    setBusy(key);
    try {
      const d = await api("POST", `/groups/${gid}/admin/${path}`, body, auth);
      setData(d);
      if (ok) notify("success", ok);
      return true;
    } catch (e) {
      if (key === "draw") setDrawError(e.message);
      else notify("error", e.message);
      return false;
    } finally {
      setBusy("");
    }
  };

  const opts = g.members.map((m) => ({ label: m.name, value: m.id, description: m.city || undefined }));
  const joinUrl = `${base()}#/join/${gid}`;
  const waiting = g.members.filter((m) => !m.hasWishlist).length;

  return (
    <ContentLayout
      header={
        <Header
          variant="h1"
          description={`Budget ${rupees(g.budget)} per gift · Exchange on ${niceDate(g.date)}`}
          actions={
            g.drawn ? (
              mine.me && <Button variant="primary" href={`#/me/${gid}/${mine.me}`}>See who I got</Button>
            ) : (
              <Button variant="primary" iconName="refresh" disabled={g.members.length < 3} loading={busy === "draw"} onClick={() => { setDrawError(""); setConfirmDraw(true); }}>
                Draw names
              </Button>
            )
          }
        >
          {g.name}
        </Header>
      }
    >
      <SpaceBetween size="l">
        {drawError && <Alert type="error" header="Can't draw names yet" dismissible onDismiss={() => setDrawError("")}>{drawError}</Alert>}

        <SnowCap><Container header={<Header variant="h2">Overview</Header>}>
          <KeyValuePairs
            columns={4}
            items={[
              { label: "Status", value: g.drawn ? <StatusIndicator type="success">Names drawn</StatusIndicator> : <StatusIndicator type="pending">Collecting people</StatusIndicator> },
              { label: "People", value: String(g.members.length) },
              { label: "Rules", value: String(g.exclusions.length) },
              { label: "Missing wishlists", value: waiting ? <StatusIndicator type="warning">{waiting}</StatusIndicator> : <StatusIndicator type="success">None</StatusIndicator> },
            ]}
          />
        </Container></SnowCap>

        {g.drawn ? (
          <Alert type="success" header="Names are drawn">
            Everyone opens their own private link to see who they're buying for. The pairs are hidden from you too. If someone drops out, mark them below and we'll re-route their gift quietly.
          </Alert>
        ) : (
          <Container header={<Header variant="h2" description="Paste it in your group chat. Anyone with the link can join until you draw names.">Join link</Header>}>
            <CopyLink url={joinUrl} />
          </Container>
        )}

        <div className="ss-fade-2"><Grid gridDefinition={[{ colspan: { default: 12, m: 7 } }, { colspan: { default: 12, m: 5 } }]}>
          <SpaceBetween size="l">
            <Table
              variant="container"
              header={<Header variant="h2" counter={`(${g.members.length})`} description={g.drawn ? "Mark someone as dropped out if they can't take part any more." : "You need at least 3 people to draw."}>People</Header>}
              items={g.members}
              trackBy="id"
              empty={<Box textAlign="center" color="inherit">No one has joined yet.</Box>}
              columnDefinitions={[
                { id: "name", header: "Name", cell: (m) => <Box variant="strong">{m.name}</Box>, isRowHeader: true },
                { id: "city", header: "City", cell: (m) => m.city || "-" },
                { id: "wish", header: "Wishlist", cell: (m) => (m.hasWishlist ? <StatusIndicator type="success">Added</StatusIndicator> : <StatusIndicator type="pending">Not yet</StatusIndicator>) },
                { id: "act", header: "", cell: (m) => <Button variant="inline-link" onClick={() => setRemoving(m)}>{g.drawn ? "Mark as dropped out" : "Remove"}</Button> },
              ]}
            />
            <Table
              variant="container"
              header={<Header variant="h2">Activity</Header>}
              items={g.log.slice().reverse()}
              columnDefinitions={[
                { id: "text", header: "Event", cell: (l) => l.text },
                { id: "t", header: "When", cell: (l) => <Box color="text-body-secondary" fontSize="body-s">{ago(l.t)}</Box> },
              ]}
              wrapLines
            />
          </SpaceBetween>

          <SpaceBetween size="l">
            {!g.drawn && (
              <Container header={<Header variant="h2" description="Couples, siblings or last year's pairs won't draw each other.">Draw rules</Header>}>
                <SpaceBetween size="m">
                  <ColumnLayout columns={2}>
                    <FormField label="Person">
                      <Select selectedOption={a} onChange={({ detail }) => { setA(detail.selectedOption); if (b?.value === detail.selectedOption.value) setB(null); }} options={opts} placeholder="Choose" />
                    </FormField>
                    <FormField label="Can't draw">
                      <Select selectedOption={b} onChange={({ detail }) => setB(detail.selectedOption)} options={opts.filter((o) => o.value !== a?.value)} placeholder="Choose" />
                    </FormField>
                  </ColumnLayout>
                  <Button
                    iconName="add-plus"
                    disabled={!a || !b}
                    loading={busy === "ex"}
                    onClick={async () => { if (await run("ex", "exclusions", { a: a.value, b: b.value })) { setA(null); setB(null); } }}
                  >
                    Add rule
                  </Button>
                  <Table
                    variant="embedded"
                    items={g.exclusions}
                    empty={<Box textAlign="center" color="text-body-secondary">No rules yet.</Box>}
                    columnDefinitions={[
                      { id: "pair", header: "Won't draw each other", cell: ([, , an, bn]) => `${an} ✕ ${bn}` },
                      { id: "x", header: "", cell: ([x, y]) => <Button variant="icon" iconName="remove" ariaLabel="Remove rule" onClick={() => run("unex", "unexclude", { a: x, b: y })} /> },
                    ]}
                  />
                </SpaceBetween>
              </Container>
            )}
            <Container header={<Header variant="h2" description="Bookmark these. They're the only way back in.">Your links</Header>}>
              <SpaceBetween size="m">
                <FormField label="Organiser link (keep private)"><CopyLink url={location.href} /></FormField>
                {mine.me && <FormField label="Your own Santa page"><CopyLink url={`${base()}#/me/${gid}/${mine.me}`} /></FormField>}
              </SpaceBetween>
            </Container>
          </SpaceBetween>
        </Grid></div>
      </SpaceBetween>

      <Modal
        visible={confirmDraw}
        onDismiss={() => setConfirmDraw(false)}
        header={`Draw names for ${g.members.length} people?`}
        footer={
          <Box float="right">
            <SpaceBetween direction="horizontal" size="xs">
              <Button variant="link" onClick={() => setConfirmDraw(false)}>Cancel</Button>
              <Button variant="primary" loading={busy === "draw"} onClick={async () => { setConfirmDraw(false); await run("draw", "draw", null, "Names drawn. Everyone can now open their private link."); }}>Draw names</Button>
            </SpaceBetween>
          </Box>
        }
      >
        After the draw, new people can't join and the rules are locked. Nobody, including you, will be able to see who got whom.
      </Modal>

      <Modal
        visible={!!removing}
        onDismiss={() => setRemoving(null)}
        header={removing ? (g.drawn ? `Mark ${removing.name} as dropped out?` : `Remove ${removing.name}?`) : ""}
        footer={
          <Box float="right">
            <SpaceBetween direction="horizontal" size="xs">
              <Button variant="link" onClick={() => setRemoving(null)}>Cancel</Button>
              <Button
                variant="primary"
                loading={busy === "rm"}
                onClick={async () => {
                  const m = removing;
                  if (await run("rm", `remove/${m.id}`, null, g.drawn ? `${m.name} has been removed. Only the people whose match changed will see a notice.` : `${m.name} removed.`)) setRemoving(null);
                }}
              >
                {g.drawn ? "Mark as dropped out" : "Remove"}
              </Button>
            </SpaceBetween>
          </Box>
        }
      >
        {g.drawn
          ? "Their gift will be re-routed. Usually only one other person's match changes, and that person gets a notice on their page. Everyone else keeps their match, and the pairs stay secret."
          : "They'll be taken out of the group and any rules that include them."}
      </Modal>
    </ContentLayout>
  );
}
