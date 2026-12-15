import { createTheme } from "@mantine/core";

// Teal is the single brand hue; status colors are chosen in lib/labels.js.
export const theme = createTheme({
  primaryColor: "teal",
  defaultRadius: "md",
  headings: { fontWeight: "650" },
});
