import { createBrowserRouter, Navigate } from "react-router-dom"
import { lazy, Suspense, type ReactNode } from "react"
import { LoadingLine } from "../components/loading"
import { CitizenShell, OfficerShell, Require } from "./shells"

const Landing = lazy(() => import("../features/account/AccountPages").then((module) => ({ default: module.Landing })))
const Missing = lazy(() => import("../features/account/AccountPages").then((module) => ({ default: module.Missing })))
const CasePage = lazy(() => import("../features/complaints/CasePage").then((module) => ({ default: module.CasePage })))
const Home = lazy(() => import("../features/citizen/Home").then((module) => ({ default: module.Home })))
const Notifications = lazy(() => import("../features/citizen/Home").then((module) => ({ default: module.Notifications })))
const MapPage = lazy(() => import("../features/map/MapPage").then((module) => ({ default: module.MapPage })))
const OfficerHome = lazy(() => import("../features/officer/OfficerPage").then((module) => ({ default: module.OfficerHome })))
const DataPage = lazy(() => import("../features/privacy/DataPage").then((module) => ({ default: module.DataPage })))
const MemoryPage = lazy(() => import("../features/privacy/PrivacyPage").then((module) => ({ default: module.MemoryPage })))
const PrivacyPage = lazy(() => import("../features/privacy/PrivacyPage").then((module) => ({ default: module.PrivacyPage })))
const ReportPage = lazy(() => import("../features/report/ReportPage").then((module) => ({ default: module.ReportPage })))
const ReportStart = lazy(() => import("../features/report/ReportPage").then((module) => ({ default: module.ReportStart })))

function page(element: ReactNode) {
  return <Suspense fallback={<LoadingLine />}>{element}</Suspense>
}

export const router = createBrowserRouter([
  { path: "/", element: page(<Landing />) },
  { path: "/login", element: <Navigate to="/" replace /> },
  { path: "/register", element: <Navigate to="/" replace /> },
  { path: "/app", element: <Require roles={["citizen", "officer"]}><CitizenShell /></Require>, children: [
    { index: true, element: page(<Home />) },
    { path: "report", element: page(<ReportStart />) },
    { path: "report/:conversationId", element: page(<ReportPage />) },
    { path: "complaints", element: <Navigate to="/app" replace /> },
    { path: "complaints/:caseId", element: page(<CasePage desk="citizen" />) },
    { path: "map", element: page(<MapPage />) },
    { path: "notifications", element: page(<Notifications />) },
    { path: "privacy", element: page(<PrivacyPage />) },
    { path: "data", element: page(<DataPage />) },
    { path: "memory", element: page(<MemoryPage />) },
  ] },
  { path: "/officer", element: <Require roles={["officer", "admin"]}><OfficerShell /></Require>, children: [
    { index: true, element: page(<OfficerHome />) },
    { path: "notifications", element: page(<Notifications caseBase="/officer/cases" />) },
    { path: "cases/:caseId", element: page(<CasePage desk="officer" />) },
  ] },
  { path: "*", element: page(<Missing />) },
])
