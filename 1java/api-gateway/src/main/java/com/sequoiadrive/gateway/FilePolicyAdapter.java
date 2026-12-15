package com.sequoiadrive.gateway;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.attribute.BasicFileAttributes;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.concurrent.TimeUnit;
import java.util.function.Consumer;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/** local: a JSON policy file, checked every 2 s; a changed file replaces the whole set, a bad one is ignored (2python FilePolicyAdapter). */
class FilePolicyAdapter implements PolicyProvider.Adapter {
    private static final Logger log = LoggerFactory.getLogger(FilePolicyAdapter.class);
    static final long POLL_INTERVAL_MS = 2000;

    /** mtime (ns) and size; null: the file was missing at the last look. */
    record Signature(long mtimeNs, long size) {}

    private final Path path;
    private final List<String> required; // a file without these names is bad: the caller looks them up per request
    private final long intervalMs;
    private volatile boolean stopped;
    private Signature seen;
    private Signature unread; // the version whose read failed last; logged once
    private Consumer<Map<String, Policy>> callback;

    FilePolicyAdapter(Path path, List<String> required, long intervalMs) {
        this.path = path;
        this.required = List.copyOf(required);
        this.intervalMs = intervalMs;
    }

    /** Load now (a bad or unreadable file here refuses to start), then poll in a daemon thread until {@link #close()}. */
    @Override
    public void watch(Consumer<Map<String, Policy>> callback) {
        try {
            seen = signature();
            callback.accept(load());
        } catch (IOException e) {
            throw new IllegalStateException("policy file " + path + " not loaded: " + e.getMessage(), e);
        }
        this.callback = callback;
        Thread t = new Thread(this::run, "policy-file");
        t.setDaemon(true);
        t.start();
    }

    /** Reload if the file's mtime or size changed since the last look; a version counts as seen only after it loaded or was invalid. */
    synchronized void checkOnce() {
        Signature sig;
        try {
            sig = signature();
        } catch (IOException e) {
            sig = null;
        }
        if (Objects.equals(sig, seen)) {
            return;
        }
        Map<String, Policy> policies;
        try {
            policies = load();
        } catch (IllegalArgumentException e) { // this version is bad for good: remember it, so it is logged once
            seen = sig;
            log.error("policy file {} not loaded, keeping the current policies: {}", path, e.getMessage());
            return;
        } catch (IOException e) { // missing, or not readable right now (file lock, permissions)
            if (sig == null || !sig.equals(unread)) {
                log.error("policy file {} not loaded, keeping the current policies: {}", path, e.toString());
            }
            unread = sig;
            if (sig == null) {
                seen = null;
            }
            return; // a file that exists stays unseen: the next poll reads it again
        }
        seen = sig;
        callback.accept(policies);
        log.info("policy file {} reloaded: {}", path, String.join(", ", new java.util.TreeSet<>(policies.keySet())));
    }

    @Override
    public void close() {
        stopped = true;
    }

    private Map<String, Policy> load() throws IOException {
        Map<String, Policy> policies = Policy.parse(read());
        List<String> missing = required.stream().filter(n -> !policies.containsKey(n)).toList();
        if (!missing.isEmpty()) {
            throw new IllegalArgumentException("missing policies: " + String.join(", ", missing));
        }
        return policies;
    }

    /** The file's text; tests override it to fail a read. */
    String read() throws IOException {
        return Files.readString(path, java.nio.charset.StandardCharsets.UTF_8);
    }

    private Signature signature() throws IOException {
        BasicFileAttributes a = Files.readAttributes(path, BasicFileAttributes.class);
        return new Signature(a.lastModifiedTime().to(TimeUnit.NANOSECONDS), a.size());
    }

    private void run() {
        while (!stopped) {
            try {
                Thread.sleep(intervalMs);
            } catch (InterruptedException e) {
                return;
            }
            if (!stopped) {
                checkOnce();
            }
        }
    }
}
