import { createTheme } from "@mui/material/styles";

export const theme = createTheme({
  palette: {
    mode: "light",
    primary: { main: "#1b64be" },
    background: { default: "#f9f9f9", paper: "#ffffff" },
    text: { primary: "#191919", secondary: "#666666" },
  },
  shape: { borderRadius: 8 },
  typography: {
    fontFamily: "system-ui, -apple-system, 'Segoe UI', Roboto, Arial, sans-serif",
    h1: { fontSize: "1.25rem", fontWeight: 600 },
    h2: { fontSize: "1rem", fontWeight: 600 },
  },
  components: {
    MuiCard: { defaultProps: { variant: "outlined" } },
  },
});
