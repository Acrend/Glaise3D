//! The rules of the access gate: when it must be on, who is kept waiting, which writes are refused.
//!
//! Glaise3D has no accounts. On its own machine it listens on the loopback address and asks for
//! nothing. Reached from another machine, it asks once for one token chosen by its owner, then
//! recognises the browser by a session. These functions decide; the server reads the
//! environment, the clock and the request headers, and answers.
//!
//! Time is a number of seconds from any fixed start, given by the caller.

use std::collections::VecDeque;
use std::net::IpAddr;

/// A shorter token is refused at start: it could be found by trying.
pub const MIN_TOKEN_LENGTH: usize = 16;
/// Wrong tokens one address may send within [`WINDOW_SECONDS`] before it is kept waiting.
pub const MAX_FAILURES_PER_CLIENT: usize = 5;
/// Wrong tokens all addresses together may send within the window. Behind a proxy every client
/// may show the same address, and one attacker may show many: this bounds both.
pub const MAX_FAILURES_OVERALL: usize = 30;
/// How long a wrong token counts against its sender.
pub const WINDOW_SECONDS: u64 = 600;

/// Whether the gate is on, decided once at start.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Gate {
    /// No token was set: every request is served.
    Open,
    /// Requests need a session, which the token gives.
    Token(String),
}

/// Why the control plane refuses to start.
#[derive(Debug, Clone, PartialEq, Eq, thiserror::Error)]
pub enum StartRefusal {
    #[error("the access token has {length} characters: it needs {MIN_TOKEN_LENGTH} at least")]
    TokenTooShort { length: usize },
    #[error(
        "the application is published on {address}, which other machines can reach, and no access \
         token is set: set GLAISE_ACCESS_TOKEN, or say that it is published on this machine only \
         (GLAISE_PUBLISHED_ADDRESS=127.0.0.1)"
    )]
    PublishedWithoutToken { address: String },
}

/// Reads the two settings of the gate. `token` is the access token and `published` the address
/// of this machine the application is published on; both may be absent or empty.
///
/// The application never starts reachable from another machine without a token: an address that
/// is not a loopback address, or that cannot be read, counts as reachable.
pub fn gate(token: Option<&str>, published: Option<&str>) -> Result<Gate, StartRefusal> {
    let token = token.map(str::trim).filter(|token| !token.is_empty());
    let published = published.map(str::trim).filter(|address| !address.is_empty());
    match (token, published) {
        (Some(token), _) if token.chars().count() < MIN_TOKEN_LENGTH => {
            Err(StartRefusal::TokenTooShort { length: token.chars().count() })
        }
        (Some(token), _) => Ok(Gate::Token(token.to_owned())),
        (None, Some(address)) if !is_loopback(address) => {
            Err(StartRefusal::PublishedWithoutToken { address: address.to_owned() })
        }
        (None, _) => Ok(Gate::Open),
    }
}

fn is_loopback(address: &str) -> bool {
    let bare = address.trim_start_matches('[').trim_end_matches(']');
    bare.eq_ignore_ascii_case("localhost")
        || bare.parse::<IpAddr>().is_ok_and(|ip| ip.is_loopback())
}

/// Whether `presented` is the token. The time it takes depends on the length of `presented`
/// only, never on how many of its first characters are right.
pub fn same_token(presented: &str, expected: &str) -> bool {
    let (presented, expected) = (presented.as_bytes(), expected.as_bytes());
    let mut difference = presented.len() ^ expected.len();
    for (index, byte) in presented.iter().enumerate() {
        let other = expected.get(index % expected.len().max(1)).copied().unwrap_or(0);
        difference |= usize::from(byte ^ other);
    }
    // Nothing is the token when there is none.
    difference == 0 && !expected.is_empty()
}

/// The wrong tokens of the last [`WINDOW_SECONDS`], to keep an address that guesses waiting.
///
/// A wrong token is recorded only when it was compared, and nothing is compared for an address
/// that is kept waiting: the list never holds more than [`MAX_FAILURES_OVERALL`] entries.
#[derive(Debug, Default)]
pub struct Attempts {
    /// When, and from which address, oldest first.
    failures: VecDeque<(u64, String)>,
}

impl Attempts {
    /// How many seconds `client` must wait before its next token is compared; `None` when it
    /// may try now. Call it before comparing, and compare nothing while it says to wait.
    pub fn wait(&mut self, client: &str, now: u64) -> Option<u64> {
        self.forget_old(now);
        let all: Vec<u64> = self.failures.iter().map(|(at, _)| *at).collect();
        let own: Vec<u64> =
            self.failures.iter().filter(|(_, from)| from == client).map(|(at, _)| *at).collect();
        // A count is back under its limit when the failure that fills it leaves the window.
        let filling = |times: &[u64], limit: usize| {
            times.len().checked_sub(limit).and_then(|index| times.get(index).copied())
        };
        let decides = filling(&all, MAX_FAILURES_OVERALL)
            .into_iter()
            .chain(filling(&own, MAX_FAILURES_PER_CLIENT))
            .max()?;
        Some((decides + WINDOW_SECONDS).saturating_sub(now).max(1))
    }

    /// Records a wrong token from `client`.
    pub fn failed(&mut self, client: &str, now: u64) {
        self.forget_old(now);
        self.failures.push_back((now, client.to_owned()));
    }

    /// Forgets the wrong tokens of `client`, which has just sent the right one.
    pub fn succeeded(&mut self, client: &str) {
        self.failures.retain(|(_, from)| from != client);
    }

    fn forget_old(&mut self, now: u64) {
        while self.failures.front().is_some_and(|(at, _)| at + WINDOW_SECONDS <= now) {
            self.failures.pop_front();
        }
    }
}

/// Whether a request sent to `host` (its `Host` header, port included) may be served.
///
/// With the gate open, the application trusts whatever reaches it, and only this machine can.
/// A page of another site can still reach it through DNS rebinding: its own name first leads
/// the browser to the attacker's server, then to 127.0.0.1. The browser then takes the API for
/// part of that site, and lets the page read and write it. Such a request carries the attacker's
/// name in `Host`, so with the gate open a request must name this machine: `localhost`, a
/// loopback address, or one of the names in `allowed` (any port).
///
/// With the gate on, nothing more is checked: the browser sends the session cookie to the name
/// it was given for, never to the attacker's. A request without `Host` comes from a program, not
/// from a page: browsers always send it.
pub fn host_allowed(gate: &Gate, host: Option<&str>, allowed: &[String]) -> bool {
    let (Gate::Open, Some(host)) = (gate, host) else { return true };
    let Some(name) = host_name(host) else { return false };
    is_loopback(name)
        || allowed.iter().map(|allowed| allowed.trim()).any(|allowed| {
            // An empty entry (`a,,b`) names nothing, not a `Host` with no name.
            !allowed.is_empty() && allowed.eq_ignore_ascii_case(name)
        })
}

/// The name in a `Host` header, without its port and without the final dot of a fully
/// qualified name: `[::1]:7900` gives `::1`, `localhost.:7900` gives `localhost`. `None` when the
/// header is not a name followed by an optional port.
fn host_name(host: &str) -> Option<&str> {
    let (name, port) = match host.strip_prefix('[') {
        Some(rest) => {
            let (name, after) = rest.split_once(']')?;
            let port = if after.is_empty() { None } else { Some(after.strip_prefix(':')?) };
            (name, port)
        }
        None => match host.split_once(':') {
            Some((name, port)) => (name, Some(port)),
            None => (host, None),
        },
    };
    let port_is_a_number = |port: &str| {
        (1..=5).contains(&port.len()) && port.bytes().all(|byte| byte.is_ascii_digit())
    };
    let name = name.strip_suffix('.').unwrap_or(name);
    (!name.is_empty() && port.is_none_or(port_is_a_number)).then_some(name)
}

/// Whether a request must be refused because another site sent it.
///
/// A browser adds `Origin` to every request that changes something. A page of another site can
/// make the browser of a person send such a request here, with that person's session; it cannot
/// forge the header. So a request that is not a plain read and whose `Origin` names another
/// host than the one it was sent to (`Host`) is refused. A request without `Origin` comes from
/// a program, not from a page, and passes.
pub fn sent_by_another_site(read_only: bool, origin: Option<&str>, host: Option<&str>) -> bool {
    if read_only {
        return false;
    }
    let Some(origin) = origin else { return false };
    let authority = origin.split_once("://").map(|(_, rest)| rest);
    match (authority, host) {
        (Some(authority), Some(host)) => !authority.eq_ignore_ascii_case(host),
        // `Origin: null` (a sandboxed page, a file) or no `Host` to compare with.
        _ => true,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const TOKEN: &str = "correct-horse-battery";

    #[test]
    fn without_a_token_the_gate_is_open_on_the_loopback_address_only() {
        assert_eq!(gate(None, None), Ok(Gate::Open));
        assert_eq!(gate(Some("  "), Some("127.0.0.1")), Ok(Gate::Open));
        assert_eq!(gate(None, Some("::1")), Ok(Gate::Open));
        assert_eq!(gate(None, Some("localhost")), Ok(Gate::Open));
        for address in ["0.0.0.0", "192.168.1.20", "::", "my-machine"] {
            assert_eq!(
                gate(None, Some(address)),
                Err(StartRefusal::PublishedWithoutToken { address: address.to_owned() })
            );
        }
    }

    #[test]
    fn a_token_turns_the_gate_on_wherever_the_application_is_published() {
        assert_eq!(gate(Some(TOKEN), Some("0.0.0.0")), Ok(Gate::Token(TOKEN.to_owned())));
        assert_eq!(gate(Some(TOKEN), None), Ok(Gate::Token(TOKEN.to_owned())));
        assert_eq!(gate(Some(" correct-horse-battery\n"), None), Ok(Gate::Token(TOKEN.to_owned())));
    }

    #[test]
    fn a_short_token_is_refused_even_on_the_loopback_address() {
        assert_eq!(
            gate(Some("fifteen-letters"), Some("127.0.0.1")),
            Err(StartRefusal::TokenTooShort { length: 15 })
        );
    }

    #[test]
    fn only_the_whole_token_is_the_token() {
        assert!(same_token(TOKEN, TOKEN));
        for wrong in ["", "correct-horse-batter", "correct-horse-batteryy", "Correct-horse-battery"]
        {
            assert!(!same_token(wrong, TOKEN), "{wrong:?}");
        }
        // A repetition of the token is not the token, and nothing equals an empty one.
        assert!(!same_token("abab", "ab"));
        assert!(!same_token("", ""), "an empty token must never open the gate");
    }

    #[test]
    fn an_address_waits_after_five_wrong_tokens_until_the_oldest_is_forgotten() {
        let mut attempts = Attempts::default();
        for second in 0..5 {
            assert_eq!(attempts.wait("a", second * 10), None);
            attempts.failed("a", second * 10);
        }
        assert_eq!(attempts.wait("a", 40), Some(560));
        assert_eq!(attempts.wait("b", 40), None, "another address is not kept waiting");
        assert_eq!(attempts.wait("a", 599), Some(1));
        assert_eq!(attempts.wait("a", 600), None, "the first failure has left the window");
        attempts.failed("a", 600);
        assert_eq!(attempts.wait("a", 600), Some(10), "the failure of second 10 now decides");
    }

    #[test]
    fn the_right_token_clears_the_failures_of_its_address_only() {
        let mut attempts = Attempts::default();
        for _ in 0..4 {
            attempts.failed("a", 0);
            attempts.failed("b", 0);
        }
        attempts.succeeded("a");
        attempts.failed("a", 1);
        assert_eq!(attempts.wait("a", 1), None);
        attempts.failed("b", 1);
        assert_eq!(attempts.wait("b", 1), Some(599));
    }

    #[test]
    fn many_addresses_together_are_kept_waiting_too() {
        let mut attempts = Attempts::default();
        for client in 0..MAX_FAILURES_OVERALL {
            assert_eq!(attempts.wait(&client.to_string(), 0), None);
            attempts.failed(&client.to_string(), 0);
        }
        assert_eq!(attempts.wait("someone new", 5), Some(595));
        assert_eq!(attempts.wait("someone new", WINDOW_SECONDS), None);
    }

    #[test]
    fn with_the_gate_open_only_names_of_this_machine_are_served() {
        let allowed = vec!["glaise".to_owned(), " studio.lan ".to_owned(), String::new()];
        for host in [
            "localhost:7900",
            "LOCALHOST",
            "127.0.0.1:7900",
            "127.0.0.2",
            "[::1]:7900",
            "[::1]",
            "glaise:8080",
            "Studio.lan:7900",
            "localhost.:7900",
            "localhost.",
        ] {
            assert!(host_allowed(&Gate::Open, Some(host), &allowed), "{host}");
        }
        for host in [
            "attacker.example:7900",
            "attacker.example",
            "192.168.1.20:7900",
            "localhost.attacker.example",
            "glaise.attacker.example:8080",
            "[2001:db8::1]:7900",
            "",
            ":7900",
            ".",
            "localhost:not-a-port",
            "localhost:",
            "localhost:123456",
            "localhost:7900:1",
            "[::1]suffix",
            "[::1]:",
            "[::1",
            "::1",
        ] {
            assert!(!host_allowed(&Gate::Open, Some(host), &allowed), "{host}");
        }
        assert!(host_allowed(&Gate::Open, None, &[]), "a program may send no Host");
    }

    #[test]
    fn with_the_gate_on_any_host_name_is_served() {
        let gate = Gate::Token(TOKEN.to_owned());
        assert!(host_allowed(&gate, Some("my-machine.lan:7900"), &[]));
        assert!(host_allowed(&gate, Some("attacker.example"), &[]));
    }

    #[test]
    fn a_write_from_a_page_of_another_site_is_refused() {
        let host = Some("192.168.1.20:7900");
        assert!(!sent_by_another_site(true, Some("https://evil.example"), host), "a read passes");
        assert!(!sent_by_another_site(false, None, host), "a program sends no Origin");
        assert!(!sent_by_another_site(false, Some("http://192.168.1.20:7900"), host));
        assert!(!sent_by_another_site(
            false,
            Some("http://LOCALHOST:7900"),
            Some("localhost:7900")
        ));
        assert!(sent_by_another_site(false, Some("https://evil.example"), host));
        assert!(
            sent_by_another_site(false, Some("http://192.168.1.20:8000"), host),
            "another port"
        );
        assert!(sent_by_another_site(false, Some("null"), host));
        assert!(sent_by_another_site(false, Some("http://192.168.1.20:7900"), None));
    }
}
