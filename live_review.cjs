/* Live StudioNet register + review driver for HotelBookingRefundReview.
   Decrypts the genlayer-builder keystore locally; never prints secrets. */
const fs = require("fs");
const os = require("os");
const path = require("path");
const { Wallet } = require("ethers");
const { createAccount, createClient, isSuccessful } = require("genlayer-js");
const { studionet } = require("genlayer-js/chains");

const ADDRESS = "0x5E8b9F71D81666002D7BB59Af03ec3F9990c9D8D";
async function feesFor(client, functionName, args) {
  const est = await client.estimateTransactionFeesForWrite({
    address: ADDRESS, functionName, args,
    executionBudgetPerRound: 788520000000000n,
  });
  console.log("estimate feeValue:", String(est.feeValue),
    "budget:", String(est.distribution.executionBudgetPerRound));
  return { distribution: est.distribution, feeValue: est.feeValue };
}
const ARGS = [
  "case-live-001",
  "Sea Pearl Beach Resort, Cox's Bazar",
  "BK-88412",
  "2026-12-05 to 2026-12-08, deluxe sea-view double room",
  3n, 1n, 450n, 300n,
  "Room had no running water on night 1 and the sea-view room booked " +
    "was given to another guest; hotel offered no alternative, so we " +
    "left after the first night.",
  "Booking confirmation shows deluxe sea-view room, 3 nights, 450 USD " +
    "paid. Hotel message admits water pump failure and overbooking.",
  "",
];

async function main() {
  const keystore = fs.readFileSync(
    path.join(os.homedir(), ".genlayer/keystores/genlayer-builder.json"), "utf8");
  const password = fs.readFileSync(
    path.join(os.homedir(), "workspace/genlayer/.builder-account-password"), "utf8").trim();
  const wallet = await Wallet.fromEncryptedJson(keystore, password);
  const account = createAccount(wallet.privateKey);
  const client = createClient({ chain: studionet, account });

  const count = await client.readContract({
    address: ADDRESS, functionName: "get_case_count", args: [],
  });
  console.log("count before:", String(count));

  if (Number(count) === 0) {
    const hash = await client.writeContract({
      address: ADDRESS, functionName: "register_case", args: ARGS,
      fees: await feesFor(client, "register_case", ARGS),
    });
    console.log("register tx:", hash);
    const receipt = await client.waitForTransactionReceipt({
      hash, waitUntil: "decided", interval: 3000, retries: 100,
    });
    console.log("register successful:", isSuccessful(receipt));
    if (!isSuccessful(receipt)) {
      console.log(JSON.stringify(receipt, (k, v) =>
        typeof v === "bigint" ? String(v) : v).slice(0, 4000));
      process.exit(1);
    }
  }

  const reviewHash = await client.writeContract({
    address: ADDRESS, functionName: "review_case",
    args: ["case-live-001"],
    fees: await feesFor(client, "review_case", ["case-live-001"]),
  });
  console.log("review tx:", reviewHash);
  const reviewReceipt = await client.waitForTransactionReceipt({
    hash: reviewHash, waitUntil: "decided", interval: 3000, retries: 200,
  });
  console.log("review successful:", isSuccessful(reviewReceipt));
  if (!isSuccessful(reviewReceipt)) {
    console.log(JSON.stringify(reviewReceipt, (k, v) =>
      typeof v === "bigint" ? String(v) : v).slice(0, 4000));
    process.exit(1);
  }

  const result = await client.readContract({
    address: ADDRESS, functionName: "get_case", args: ["case-live-001"],
  });
  console.log(JSON.stringify(result, (k, v) =>
    typeof v === "bigint" ? Number(v) : v, 2));
}

main().catch((e) => { console.error("ERROR:", e.message || e); process.exit(1); });
