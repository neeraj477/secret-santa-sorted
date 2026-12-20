import React, { useRef, useState } from "react";
import ContentLayout from "@cloudscape-design/components/content-layout";
import Header from "@cloudscape-design/components/header";
import Container from "@cloudscape-design/components/container";
import SpaceBetween from "@cloudscape-design/components/space-between";
import Grid from "@cloudscape-design/components/grid";
import Form from "@cloudscape-design/components/form";
import FormField from "@cloudscape-design/components/form-field";
import Input from "@cloudscape-design/components/input";
import Textarea from "@cloudscape-design/components/textarea";
import DatePicker from "@cloudscape-design/components/date-picker";
import Button from "@cloudscape-design/components/button";
import Box from "@cloudscape-design/components/box";
import ColumnLayout from "@cloudscape-design/components/column-layout";
import Table from "@cloudscape-design/components/table";
import Link from "@cloudscape-design/components/link";
import Icon from "@cloudscape-design/components/icon";
import { api, lines, myGroups, newKey, remember, setTitle } from "../api.js";
import { SnowCap, WinterHero } from "../winter.jsx";

const STEPS = [
  ["share", "Share one link", "Create a group and paste the join link in your group chat."],
  ["edit", "Friends add a wishlist", "Each person adds their city and a few gift ideas. No sign-up."],
  ["security", "Set the rules", "Couples, siblings or last year's pairs won't draw each other."],
  ["refresh", "Draw names", "Everyone sees only their own person. Not even you can see the pairs."],
];

export default function Home({ notify }) {
  const now = new Date();
  const todayIso = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
  const xmasYear = now.getMonth() === 11 && now.getDate() > 25 ? now.getFullYear() + 1 : now.getFullYear();
  const [f, setF] = useState({ name: "", organizerName: "", organizerCity: "", budget: "500", date: `${xmasYear}-12-25`, wishlist: "" });
  const [busy, setBusy] = useState(false);
  const [tried, setTried] = useState(false);
  const key = useRef(newKey()); // one key per group being created, reused on retries
  React.useEffect(() => setTitle(""), []);
  const set = (k) => ({ detail }) => { key.current = newKey(); setF((x) => ({ ...x, [k]: detail.value })); };
  const mine = Object.entries(myGroups());

  const submit = async () => {
    setTried(true);
    if (!f.name.trim() || !f.organizerName.trim() || !f.date || f.date < todayIso) return;
    setBusy(true);
    try {
      const r = await api("POST", "/groups", { ...f, wishlist: lines(f.wishlist) }, { key: key.current });
      remember(r.groupId, { name: f.name, admin: r.adminToken, me: r.memberToken });
      location.hash = `#/admin/${r.groupId}/${r.adminToken}`;
    } catch (e) {
      notify("error", e.message);
      setBusy(false);
    }
  };

  return (
    <ContentLayout>
      <SpaceBetween size="xl">
        <WinterHero title="Secret Santa, Sorted">
          A Secret Santa for friends in different cities. Set a budget, share one link, and draw names that respect who shouldn't get whom. If someone drops out late, we fix it without spoiling anyone else's surprise.
          <div><Countdown /></div>
        </WinterHero>
        <div className="ss-fade"><Container>
          <ColumnLayout columns={4} variant="text-grid">
            {STEPS.map(([icon, title, text], i) => (
              <div key={title}>
                <Box variant="awsui-key-label">
                  <Icon name={icon} /> Step {i + 1}
                </Box>
                <Box variant="h3" padding={{ top: "xxs" }}>{title}</Box>
                <Box variant="p" color="text-body-secondary">{text}</Box>
              </div>
            ))}
          </ColumnLayout>
        </Container></div>

        <div className="ss-fade-2"><Grid gridDefinition={[{ colspan: { default: 12, m: 7 } }, { colspan: { default: 12, m: 5 } }]}>
          <form onSubmit={(e) => { e.preventDefault(); submit(); }}>
            <Form
              actions={<Button variant="primary" loading={busy} formAction="submit">Create group</Button>}
            >
              <SnowCap holly><Container header={<Header variant="h2" description="Takes about 30 seconds.">Start a group</Header>}>
                <SpaceBetween size="l">
                  <FormField label="Group name" errorText={tried && !f.name.trim() ? "Give your group a name." : ""}>
                    <Input value={f.name} onChange={set("name")} placeholder="College gang 2026" />
                  </FormField>
                  <ColumnLayout columns={2}>
                    <FormField label="Your name" errorText={tried && !f.organizerName.trim() ? "Enter your name." : ""}>
                      <Input value={f.organizerName} onChange={set("organizerName")} placeholder="Neeraj" />
                    </FormField>
                    <FormField label="Your city" description="Used to work out posting dates.">
                      <Input value={f.organizerCity} onChange={set("organizerCity")} placeholder="Ranchi" />
                    </FormField>
                  </ColumnLayout>
                  <ColumnLayout columns={2}>
                    <FormField label="Budget per gift" constraintText="In rupees.">
                      <Input type="number" inputMode="numeric" value={f.budget} onChange={set("budget")} />
                    </FormField>
                    <FormField label="Exchange date" errorText={tried && f.date && f.date < todayIso ? "That date has already passed." : ""}>
                      <DatePicker
                        value={f.date}
                        onChange={set("date")}
                        placeholder="YYYY/MM/DD"
                        isDateEnabled={(d) => d >= new Date(now.getFullYear(), now.getMonth(), now.getDate())}
                        openCalendarAriaLabel={() => "Choose exchange date"}
                      />
                    </FormField>
                  </ColumnLayout>
                  <FormField label={<span>Your wishlist <i>- optional</i></span>} description="One gift idea per line.">
                    <Textarea value={f.wishlist} onChange={set("wishlist")} placeholder={"Woollen socks\nA good book"} rows={3} />
                  </FormField>
                </SpaceBetween>
              </Container></SnowCap>
            </Form>
          </form>

          <SpaceBetween size="l">
            <Container header={<Header variant="h2">Why it's different</Header>}>
              <SpaceBetween size="m">
                <Box><Box variant="strong">The draw always works.</Box> It's solved as a matching problem, so if your rules make a draw impossible, it tells you exactly who's blocking it.</Box>
                <Box><Box variant="strong">Truly secret.</Box> The organiser's view never contains the pairs.</Box>
                <Box><Box variant="strong">Late dropouts, handled.</Box> Usually only one other person's match changes, and nobody else finds out who had whom.</Box>
                <Box><Box variant="strong">Ship-by dates.</Box> Buying for someone in another city? You'll know when to post it.</Box>
              </SpaceBetween>
            </Container>
            {mine.length > 0 && (
              <Table
                variant="container"
                header={<Header variant="h2" counter={`(${mine.length})`}>Your groups</Header>}
                items={mine}
                columnDefinitions={[
                  { id: "name", header: "Group", cell: ([gid, g]) => g.name || gid },
                  {
                    id: "open",
                    header: "Open",
                    cell: ([gid, g]) => (
                      <SpaceBetween direction="horizontal" size="s">
                        {g.admin && <Link href={`#/admin/${gid}/${g.admin}`}>Organise</Link>}
                        {g.me && <Link href={`#/me/${gid}/${g.me}`}>My page</Link>}
                      </SpaceBetween>
                    ),
                  },
                ]}
              />
            )}
          </SpaceBetween>
        </Grid></div>
      </SpaceBetween>
    </ContentLayout>
  );
}

function Countdown() {
  const [now, setNow] = useState(Date.now());
  React.useEffect(() => { const t = setInterval(() => setNow(Date.now()), 1000); return () => clearInterval(t); }, []);
  const d = new Date(); let xmas = new Date(d.getFullYear(), 11, 25);
  if (d > new Date(d.getFullYear(), 11, 26)) xmas = new Date(d.getFullYear() + 1, 11, 25);
  let s = Math.max(0, Math.floor((xmas - now) / 1000));
  const days = Math.floor(s / 86400); s %= 86400;
  const hh = String(Math.floor(s / 3600)).padStart(2, "0"); s %= 3600;
  const mm = String(Math.floor(s / 60)).padStart(2, "0"); const ss = String(s % 60).padStart(2, "0");
  return <span className="ss-countdown">🎄 Christmas in <b>{days}d {hh}:{mm}:{ss}</b></span>;
}
