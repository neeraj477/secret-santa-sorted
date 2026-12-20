import React from "react";
import Box from "@cloudscape-design/components/box";
import Spinner from "@cloudscape-design/components/spinner";
import Container from "@cloudscape-design/components/container";
import Header from "@cloudscape-design/components/header";
import Button from "@cloudscape-design/components/button";
import CopyToClipboard from "@cloudscape-design/components/copy-to-clipboard";

export function Loading() {
  return (
    <Box textAlign="center" padding="xxl">
      <Spinner size="large" />
    </Box>
  );
}

export function ErrorState({ message }) {
  return (
    <Container header={<Header variant="h2">We couldn't open this page</Header>}>
      <Box variant="p">{message}</Box>
      <Button href="#/" variant="primary">Back to start</Button>
    </Container>
  );
}

export function CopyLink({ url }) {
  return (
    <div style={{ display: "flex", gap: 8, alignItems: "center", minWidth: 0 }}>
      <div style={{ flex: 1, minWidth: 0, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap", fontFamily: "monospace", fontSize: 13 }}>{url}</div>
      <CopyToClipboard copyButtonText="Copy" copySuccessText="Link copied" copyErrorText="Couldn't copy" textToCopy={url} />
    </div>
  );
}

export function useAsync(fn, deps) {
  const [state, setState] = React.useState({ loading: true });
  const reload = React.useCallback(() => {
    return fn().then((data) => setState({ data }), (error) => setState({ error }));
  }, deps); // eslint-disable-line
  React.useEffect(() => { reload(); }, [reload]);
  return [state, reload, (data) => setState({ data })];
}
