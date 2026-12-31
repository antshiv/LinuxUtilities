package com.antshiv.network;

import android.app.*;
import android.content.*;
import android.content.pm.PackageManager;
import android.graphics.*;
import android.graphics.drawable.GradientDrawable;
import android.net.*;
import android.os.*;
import android.view.*;
import android.widget.*;
import java.io.*;
import java.net.*;
import java.util.*;
import java.util.concurrent.*;
import org.json.*;

public final class MainActivity extends Activity {
  private static final String HUB = "10.77.0.1", WG = "com.wireguard.android";
  private static final String CONTROL = WG + ".permission.CONTROL_TUNNELS";
  private static final int BG = 0xff171b1a,
      CARD = 0xff232c29,
      MINT = 0xff93dbba,
      LIGHT = 0xffffffff,
      SUB = 0xffc8cdcc,
      CONIFER = 0xff35473f,
      ALERT = 0xffff9d91;
  private final ExecutorService worker = Executors.newSingleThreadExecutor();
  private final Handler ui = new Handler(Looper.getMainLooper());
  private LinearLayout list;
  private TextView status, detail;
  private Button toggle;
  private boolean busy, visible, connected, pendingUp;
  private SharedPreferences prefs;
  private Typeface oswald, bold;

  private int dp(int n) {
    return Math.round(n * getResources().getDisplayMetrics().density);
  }

  private GradientDrawable surface(int color, int radius) {
    GradientDrawable bg = new GradientDrawable();
    bg.setCornerRadius(dp(radius));
    bg.setColor(color);
    return bg;
  }

  private LinearLayout group(LinearLayout parent, int direction) {
    LinearLayout g = new LinearLayout(this);
    g.setOrientation(direction);
    g.setGravity(Gravity.CENTER_VERTICAL);
    if (parent != null) parent.addView(g, new LinearLayout.LayoutParams(-1, -2));
    return g;
  }

  private TextView text(LinearLayout parent, String value, int size, int color, boolean fill) {
    TextView v = new TextView(this);
    v.setTypeface(oswald);
    v.setText(value);
    v.setTextSize(size);
    v.setTextColor(color);
    v.setPadding(0, dp(3), 0, dp(3));
    parent.addView(v, new LinearLayout.LayoutParams(fill ? 0 : -2, -2, fill ? 1 : 0));
    return v;
  }

  private Button action(
      LinearLayout row, String label, boolean primary, View.OnClickListener listener) {
    Button b = new Button(this);
    b.setAllCaps(false);
    b.setTypeface(oswald);
    b.setTextSize(16);
    b.setText(label);
    b.setMinWidth(0);
    b.setMinimumWidth(0);
    b.setMinHeight(dp(44));
    b.setMinimumHeight(dp(44));
    b.setPadding(dp(12), dp(6), dp(12), dp(6));
    b.setBackground(surface(primary ? LIGHT : CONIFER, 11));
    b.setTextColor(primary ? BG : LIGHT);
    b.setOnClickListener(listener);
    LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(-2, -2);
    lp.setMargins(dp(4), dp(4), 0, dp(4));
    row.addView(b, lp);
    return b;
  }

  private void toast(String value) {
    Toast.makeText(this, value, Toast.LENGTH_LONG).show();
  }

  private void copy(String value) {
    getSystemService(ClipboardManager.class)
        .setPrimaryClip(ClipData.newPlainText("Antshiv Network", value));
    if (Build.VERSION.SDK_INT < 33) toast("Copied");
  }

  private void wireguard() {
    Intent launch = getPackageManager().getLaunchIntentForPackage(WG);
    if (launch != null) startActivity(launch);
    else toast("Install the official WireGuard app first.");
  }

  private String tunnel() {
    return prefs.getString("tunnel", "Antshiv");
  }

  private void settings() {
    EditText input = new EditText(this);
    input.setSingleLine();
    input.setText(tunnel());
    new AlertDialog.Builder(this)
        .setTitle("WireGuard tunnel name")
        .setMessage(
            "Match the name in WireGuard exactly. For optional switching, enable Allow remote"
                + " control apps in WireGuard settings and grant permission here. You can also use"
                + " WireGuard directly.")
        .setView(input)
        .setPositiveButton(
            "Save",
            (d, n) -> {
              String name = input.getText().toString().trim();
              if (name.matches("[A-Za-z0-9_=+.-]{1,15}"))
                prefs.edit().putString("tunnel", name).apply();
              else toast("Enter a valid WireGuard name.");
            })
        .setNegativeButton("Cancel", null)
        .show();
  }

  private void switchTunnel(boolean up) {
    pendingUp = up;
    if (checkSelfPermission(CONTROL) != PackageManager.PERMISSION_GRANTED) {
      requestPermissions(new String[] {CONTROL}, 12);
      return;
    }
    Intent request = new Intent(WG + ".action.SET_TUNNEL_" + (up ? "UP" : "DOWN"));
    request.setClassName(WG, WG + ".model.TunnelManager$IntentReceiver");
    request.putExtra("tunnel", tunnel());
    try {
      sendBroadcast(request);
      toast("Requested " + tunnel() + ". If unchanged, check WireGuard settings.");
    } catch (SecurityException e) {
      toast("Use WireGuard to switch the tunnel.");
    }
    ui.postDelayed(this::refresh, 2200);
  }

  @Override
  public void onRequestPermissionsResult(int code, String[] names, int[] results) {
    super.onRequestPermissionsResult(code, names, results);
    if (code == 12 && results.length > 0 && results[0] == PackageManager.PERMISSION_GRANTED)
      switchTunnel(pendingUp);
    else toast("Remote control unavailable. Tap WireGuard to switch manually.");
  }

  @Override
  public void onCreate(Bundle state) {
    super.onCreate(state);
    oswald = Typeface.createFromAsset(getAssets(), "oswald.ttf");
    bold = Typeface.createFromAsset(getAssets(), "oswald_bold.ttf");
    prefs = getSharedPreferences("network", MODE_PRIVATE);
    LinearLayout root = group(null, LinearLayout.VERTICAL);
    root.setBackgroundColor(BG);
    root.setOnApplyWindowInsetsListener(
        (view, insets) -> {
          view.setPadding(
              dp(16) + insets.getSystemWindowInsetLeft(),
              dp(8) + insets.getSystemWindowInsetTop(),
              dp(16) + insets.getSystemWindowInsetRight(),
              dp(8) + insets.getSystemWindowInsetBottom());
          return insets;
        });
    setContentView(root);
    LinearLayout bar = group(root, 0);
    ImageView logo = new ImageView(this);
    logo.setImageResource(R.drawable.wordmark);
    logo.setColorFilter(Color.WHITE, PorterDuff.Mode.SRC_IN);
    logo.setContentDescription("Antshiv Robotics");
    bar.addView(logo, new LinearLayout.LayoutParams(dp(56),dp(38)));
    TextView title = text(bar, "NETWORK", 22, LIGHT, true);
    title.setTypeface(bold);
    title.setLetterSpacing(0.06f);
    title.setPadding(dp(12),0,0,0);
    bar.setPadding(0,dp(6),0,dp(8));
    action(bar, "Settings", false, v -> settings());
    status = text(root, "Checking VPN…", 25, LIGHT, false);
    status.setTypeface(bold);
    detail = text(root, "", 14, SUB, false);
    LinearLayout controls = group(root, 0);
    toggle =
        action(
            controls,
            "Connect",
            true,
            v -> {
              if (!connected) switchTunnel(true);
              else
                new AlertDialog.Builder(this)
                    .setTitle("Disconnect " + tunnel() + "?")
                    .setMessage("This will interrupt active VPN connections.")
                    .setNegativeButton("Cancel", null)
                    .setPositiveButton("Disconnect", (d, n) -> switchTunnel(false))
                    .show();
            });
    action(controls, "WireGuard", false, v -> wireguard());
    action(controls, "Refresh", false, v -> refresh());
    ScrollView sc = new ScrollView(this);
    root.addView(sc, new LinearLayout.LayoutParams(-1, 0, 1));
    list = group(null, 1);
    sc.addView(list);
    text(
        root,
        "Handshake activity indicates VPN use. SSH requires a separate login.",
        12,
        SUB,
        false);
  }

  private void ssh(String ip) {
    String command = "ssh " + (ip.equals(HUB) ? "" : "-J antshiv@" + HUB + " ") + "antshiv@" + ip;
    new AlertDialog.Builder(this)
        .setTitle("SSH access")
        .setMessage(
            command
                + "\n\n"
                + (ip.equals(HUB)
                    ? "Open the hub in an installed SSH client."
                    : "In your SSH client, configure Ryzen as the jump host. Or paste this command"
                          + " in Termux."))
        .setPositiveButton("Copy command", (d, n) -> copy(command))
        .setNeutralButton(
            "Open hub",
            (d, n) -> {
              try {
                startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse("ssh://antshiv@" + HUB)));
              } catch (ActivityNotFoundException e) {
                toast("No SSH handler installed. Copy the command instead.");
              }
            })
        .setNegativeButton("Cancel", null)
        .show();
  }

  private void draw(JSONObject result, String local) throws JSONException {
    JSONArray rows = result.getJSONArray("devices");
    long stamp = result.getLong("updated");
    if (Math.abs(System.currentTimeMillis() / 1000 - stamp) > 110)
      throw new JSONException("Expired directory");
    list.removeAllViews();
    ArrayList<JSONObject> sorted = new ArrayList<>();
    for (int i = 0; i < rows.length(); i++) {
      JSONObject r = rows.getJSONObject(i);
      if (!r.getString("ip").matches("10\\.77\\.0\\.[0-9]{1,3}"))
        throw new JSONException("Unexpected address");
      sorted.add(r);
    }
    sorted.sort(
        (a, b) ->
            Integer.compare(
                Integer.parseInt(a.optString("ip").substring(8)),
                Integer.parseInt(b.optString("ip").substring(8))));
    for (JSONObject r : sorted) {
      String ip = r.getString("ip"), name = r.getString("name");
      boolean self = ip.equals(local), hub = ip.equals(HUB);
      long seen = r.getLong("seen"), age = Math.max(0, System.currentTimeMillis() / 1000 - seen);
      boolean recent = hub || self || (seen > 0 && age < 181);
      LinearLayout card = group(list, 1);
      card.setBackground(surface(CARD, 12));
      card.setPadding(dp(16), dp(10), dp(12), dp(10));
      ((LinearLayout.LayoutParams) card.getLayoutParams()).topMargin = dp(10);
      LinearLayout row = group(card, 0);
      text(row, name, 20, LIGHT, true).setTypeface(bold);
      text(
          row,
          self
              ? "This phone"
              : hub
                  ? "VPN hub"
                  : !recent
                      ? (seen == 0 ? "Not yet seen" : age / 60 + " min ago")
                      : "Recent handshake",
          13,
          recent ? MINT : ALERT,
          false);
      LinearLayout actions = group(card, 0);
      text(actions, ip, 16, SUB, true).setTypeface(Typeface.MONOSPACE);
      action(actions, "Copy IP", false, v -> copy(ip));
      if (!self) action(actions, "SSH", false, v -> ssh(ip));
    }
    connected = true;
    status.setText("Connected");
    status.setTextColor(MINT);
    detail.setText(local + "    •    " + rows.length() + " devices    •    Ryzen");
    toggle.setText("Disconnect");
  }

  private void unavailable(String message) {
    connected = false;
    status.setText("Directory unavailable");
    status.setTextColor(ALERT);
    detail.setText(message);
    toggle.setText("Connect");
    list.removeAllViews();
    text(
        list,
        "Open WireGuard and enable your enrolled profile. For mobile data, use the public endpoint."
            + " Then tap Refresh.",
        16,
        SUB,
        false);
  }

  private final Runnable tick =
      new Runnable() {
        public void run() {
          refresh();
          ui.postDelayed(this, 30000);
        }
      };

  @Override
  protected void onResume() {
    super.onResume();
    visible = true;
    ui.post(tick);
  }

  @Override
  protected void onPause() {
    visible = false;
    ui.removeCallbacks(tick);
    super.onPause();
  }

  @Override
  protected void onDestroy() {
    worker.shutdownNow();
    super.onDestroy();
  }

  private void refresh() {
    if (!visible || busy) return;
    busy = true;
    worker.execute(
        () -> {
          try {
            ConnectivityManager cm = getSystemService(ConnectivityManager.class);
            Network vpn = null;
            String local = "";
            for (Network n : cm.getAllNetworks()) {
              NetworkCapabilities caps = cm.getNetworkCapabilities(n);
              LinkProperties props = cm.getLinkProperties(n);
              if (caps == null
                  || !caps.hasTransport(NetworkCapabilities.TRANSPORT_VPN)
                  || props == null) continue;
              for (LinkAddress a : props.getLinkAddresses()) {
                String addr = a.getAddress().getHostAddress();
                if (addr.startsWith("10.77.0.")) {
                  vpn = n;
                  local = addr;
                  break;
                }
              }
              if (vpn != null) break;
            }
            if (vpn == null) throw new IOException("No matching VPN");
            URL url = new URL("http://" + HUB + ":8787/devices.json");
            HttpURLConnection conn =
                (HttpURLConnection) vpn.openConnection(url, java.net.Proxy.NO_PROXY);
            conn.setInstanceFollowRedirects(false);
            conn.setUseCaches(false);
            conn.setConnectTimeout(4500);
            conn.setReadTimeout(4500);
            ByteArrayOutputStream buf = new ByteArrayOutputStream();
            try {
              if (conn.getResponseCode() != 200) throw new IOException();
              try (InputStream in = conn.getInputStream()) {
                byte[] chunk = new byte[4096];
                int count;
                while ((count = in.read(chunk)) != -1) {
                  if (buf.size() + count > 131072) throw new IOException();
                  buf.write(chunk, 0, count);
                }
              }
            } finally {
              conn.disconnect();
            }
            final JSONObject data = new JSONObject(buf.toString("UTF-8"));
            final String address = local;
            ui.post(
                () -> {
                  busy = false;
                  if (!visible) return;
                  try {
                    draw(data, address);
                  } catch (JSONException e) {
                    unavailable("Check the hub clock and directory.");
                  }
                });
          } catch (Exception e) {
            ui.post(
                () -> {
                  busy = false;
                  if (visible) unavailable("Could not reach the directory over WireGuard.");
                });
          }
        });
  }
}
