import { ClerkFailed, SignInButton, SignUpButton } from "@clerk/nextjs";

export default function Welcome({ loading }: { loading: boolean }) {
  return (
    <section className="welcome">
      <p>Watch cheaper AI models earn their place, a runaway agent get stopped, and a bad model get rolled back.
        Your run is saved to your account for 7 days.</p>
      <div className="controls">
        <SignUpButton mode="modal"><button className="primary" disabled={loading}>Create a free account</button></SignUpButton>
        <SignInButton mode="modal"><button disabled={loading}>Sign in</button></SignInButton>
      </div>
      <ClerkFailed><p className="error" role="alert">Sign-in could not load. Check your connection or ad blocker, then refresh.</p></ClerkFailed>
      <img src="/dashboard.jpg" width={1278} height={860} alt="CostPilot dashboard showing spend with and without CostPilot, a stopped agent and the decision log" />
    </section>
  );
}
