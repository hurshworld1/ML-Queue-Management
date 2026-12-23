import React from "react";
import ReactDOM from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import "@fontsource-variable/overpass";
import "./styles.css";
import App from "./App";
import { LiveProvider } from "./live";
ReactDOM.createRoot(document.getElementById("root")).render(<BrowserRouter><LiveProvider><App /></LiveProvider></BrowserRouter>);
