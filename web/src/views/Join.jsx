import React, { useEffect, useRef, useState } from "react";
import ContentLayout from "@cloudscape-design/components/content-layout";
import Header from "@cloudscape-design/components/header";
import Container from "@cloudscape-design/components/container";
import SpaceBetween from "@cloudscape-design/components/space-between";
import Grid from "@cloudscape-design/components/grid";
import Form from "@cloudscape-design/components/form";
import FormField from "@cloudscape-design/components/form-field";
import Input from "@cloudscape-design/components/input";
import Textarea from "@cloudscape-design/components/textarea";
import Button from "@cloudscape-design/components/button";
import Box from "@cloudscape-design/components/box";
import KeyValuePairs from "@cloudscape-design/components/key-value-pairs";
import Badge from "@cloudscape-design/components/badge";
import Alert from "@cloudscape-design/components/alert";
import ColumnLayout from "@cloudscape-design/components/column-layout";
import { api, lines, newKey, niceDate, remember, rupees, setTitle } from "../api.js";
import { ErrorState, Loading, useAsync } from "../ui.jsx";
import { SnowCap } from "../winter.jsx";

export default function Join({ gid, notify, setCrumb }) {
  const [state] = useAsync(() => api("GET", `/groups/${gid}/public`), [gid]);
  const [f, setF] = useState({ name: "", city: "", wishlist: "" });
  const [busy, setBusy] = useState(false);
  const [tried, setTried] = useState(false);
  const key = useRef(newKey());
  const set = (k) => ({ detail }) => { key.current = newKey(); setF((x) => ({ ...x, [k]: detail.value })); };
  const g = state.data;
  useEffect(() => { if (g) { setCrumb([{ text: g.name, href: location.hash }, { text: "Join", href: location.hash }]); setTitle(`Join ${g.name}`); } }, [g]);

  if (state.loading) return <Loading />;
  if (state.error) return <ErrorState message={state.error.message} />;

  const submit = async () => {
    setTried(true);
    if (!f.name.trim()) return;
    setBusy(true);
    try {
      const r = await api("POST", `/groups/${gid}/join`, { ...f, wishlist: lines(f.wishlist) }, { key: key.current });
      remember(gid, { name: g.name, me: r.memberToken });
      location.hash = `#/me/${gid}/${r.memberToken}`;
    } catch (e) {
      notify("error", e.message);
      setBusy(false);
    }
  };

  return (
    <ContentLayout header={<Header variant="h1" description="You've been invited to a Secret Santa.">{g.name}</Header>}>
      <Grid gridDefinition={[{ colspan: { default: 12, m: 5 } }, { colspan: { default: 12, m: 7 } }]}>
        <SnowCap><Container header={<Header variant="h2" counter={`(${g.members.length})`}>Exchange details</Header>}>
          <SpaceBetween size="l">
            <KeyValuePairs
              columns={2}
              items={[
                { label: "Budget per gift", value: rupees(g.budget) },
                { label: "Exchange date", value: niceDate(g.date) },
              ]}
            />
            <div>
              <Box variant="awsui-key-label">Already joined</Box>
              <Box padding={{ top: "xs" }}>
                <SpaceBetween direction="horizontal" size="xs">
                  {g.members.map((n, i) => <Badge key={i} color="grey">{n}</Badge>)}
                </SpaceBetween>
              </Box>
            </div>
          </SpaceBetween>
        </Container></SnowCap>

        {g.drawn ? (
          <Alert type="info" header="Names have already been drawn">Ask the organiser to include you next time.</Alert>
        ) : (
          <form onSubmit={(e) => { e.preventDefault(); submit(); }}>
            <Form actions={<Button variant="primary" loading={busy} formAction="submit">Join the exchange</Button>}>
              <Container header={<Header variant="h2" description="Your Santa will see your city and wishlist, but never your private link.">Join</Header>}>
                <SpaceBetween size="l">
                  <ColumnLayout columns={2}>
                    <FormField label="Your name" errorText={tried && !f.name.trim() ? "Enter your name." : ""}>
                      <Input value={f.name} onChange={set("name")} placeholder="Simran" />
                    </FormField>
                    <FormField label="Your city" description="So your Santa knows when to post it.">
                      <Input value={f.city} onChange={set("city")} placeholder="Patna" />
                    </FormField>
                  </ColumnLayout>
                  <FormField label="Wishlist" description="One gift idea per line.">
                    <Textarea value={f.wishlist} onChange={set("wishlist")} rows={4} placeholder={"Fuzzy socks\nDark chocolate\nAnything handmade"} />
                  </FormField>
                </SpaceBetween>
              </Container>
            </Form>
          </form>
        )}
      </Grid>
    </ContentLayout>
  );
}
