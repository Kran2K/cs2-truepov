using System;
using System.Collections.Generic;
using System.IO;
using System.Text.Json;
using System.Threading.Tasks;
using DemoFile;
using DemoFile.Game.Cs;

internal static class Program
{
    private readonly record struct EmittedEvent(
        int Tick,
        string State,
        double X,
        double Y,
        double Z,
        string CarrierSid,
        string[] Spotters);

    private static string[] DecodeSpotters(CsDemoParser demo, EntitySpottedState? es, Dictionary<int, string> byEnt)
    {
        if (es == null || es.SpottedByMask == null || es.SpottedByMask.Length == 0)
            return Array.Empty<string>();

        var mask = es.SpottedByMask;
        bool anyBit = false;
        for (int w = 0; w < mask.Length; w++)
        {
            if (mask[w] != 0)
            {
                anyBit = true;
                break;
            }
        }
        if (!anyBit)
            return Array.Empty<string>();

        byEnt.Clear();
        foreach (var p in demo.PlayersIncludingDisconnected)
        {
            if (p.SteamID != 0)
                byEnt[(int)p.EntityIndex.Value] = p.SteamID.ToString();
        }
        foreach (var p in demo.Players)
        {
            if (p.SteamID != 0)
                byEnt[(int)p.EntityIndex.Value] = p.SteamID.ToString();
        }

        var result = new List<string>(4);
        for (int word = 0; word < mask.Length; word++)
        {
            uint v = mask[word];
            if (v == 0) continue;
            for (int bit = 0; bit < 32; bit++)
            {
                if ((v & (1u << bit)) == 0) continue;
                int entIdx = word * 32 + bit + 1;
                if (byEnt.TryGetValue(entIdx, out var sid))
                    result.Add(sid);
            }
        }
        if (result.Count > 1)
            result.Sort(StringComparer.Ordinal);
        return result.Count > 0 ? result.ToArray() : Array.Empty<string>();
    }

    private static bool SpottersEqual(string[] a, string[] b)
    {
        if (a.Length != b.Length) return false;
        for (int i = 0; i < a.Length; i++)
        {
            if (!string.Equals(a[i], b[i], StringComparison.Ordinal))
                return false;
        }
        return true;
    }

    private static double Round1(float v) => float.IsFinite(v) ? Math.Round(v, 1, MidpointRounding.AwayFromZero) : 0.0;

    public static async Task<int> Main(string[] args)
    {
        if (args.Length < 1 || !File.Exists(args[0]))
        {
            Console.Error.WriteLine("Usage: c4_extractor <demo.dem>");
            return 1;
        }

        var demo = new CsDemoParser();
        var activePlanted = new SortedDictionary<uint, CPlantedC4>();
        var activeCC4 = new SortedDictionary<uint, CC4>();
        var spotterLookup = new Dictionary<int, string>(16);
        var events = new List<EmittedEvent>(2048);

        void RecordState()
        {
            int tick = demo.CurrentDemoTick.Value;
            if (tick < 0)
                return;
            string state = "none";
            double x = 0.0, y = 0.0, z = 0.0;
            string carrierSid = string.Empty;
            string[] spotters = Array.Empty<string>();

            CPlantedC4? planted = null;
            foreach (var p in activePlanted.Values)
            {
                if (p.BombTicking && !p.BombDefused)
                {
                    planted = p;
                    break;
                }
            }

            if (planted != null)
            {
                state = "planted";
                var pos = planted.Origin;
                x = Round1(pos.X);
                y = Round1(pos.Y);
                z = Round1(pos.Z);
                spotters = DecodeSpotters(demo, planted.EntitySpottedState, spotterLookup);
            }
            else if (activePlanted.Count == 0 && activeCC4.Count > 0)
            {
                CC4? cc4 = null;
                foreach (var c in activeCC4.Values)
                {
                    cc4 = c;
                    if (c.OwnerEntity != null) break;
                }

                if (cc4 != null)
                {
                    if (cc4.OwnerEntity is CCSPlayerPawn pawn)
                    {
                        state = "carried";
                        var pos = pawn.Origin;
                        x = Round1(pos.X);
                        y = Round1(pos.Y);
                        z = Round1(pos.Z);
                        var ctrl = pawn.Controller ?? pawn.OriginalController;
                        if (ctrl != null && ctrl.SteamID != 0)
                            carrierSid = ctrl.SteamID.ToString();
                        spotters = DecodeSpotters(demo, cc4.EntitySpottedState, spotterLookup);
                    }
                    else
                    {
                        state = "dropped";
                        var pos = cc4.Origin;
                        x = Round1(pos.X);
                        y = Round1(pos.Y);
                        z = Round1(pos.Z);
                        spotters = DecodeSpotters(demo, cc4.EntitySpottedState, spotterLookup);
                    }
                }
            }

            if (events.Count > 0)
            {
                var prev = events[^1];
                bool metaChanged = prev.State != state
                    || !string.Equals(prev.CarrierSid, carrierSid, StringComparison.Ordinal)
                    || !SpottersEqual(prev.Spotters, spotters);
                bool posChanged = state != "carried" && state != "none" && (
                    Math.Abs(prev.X - x) > 8.0
                    || Math.Abs(prev.Y - y) > 8.0
                    || Math.Abs(prev.Z - z) > 8.0);

                if (!metaChanged && !posChanged)
                    return;

                var entry = new EmittedEvent(tick, state, x, y, z, carrierSid, spotters);
                if (prev.Tick == tick)
                    events[^1] = entry;
                else
                    events.Add(entry);
            }
            else
            {
                if (state == "none") return;
                events.Add(new EmittedEvent(tick, state, x, y, z, carrierSid, spotters));
            }
        }

        demo.EntityEvents.CPlantedC4.Create += e => { activePlanted[e.EntityIndex.Value] = e; RecordState(); };
        demo.EntityEvents.CPlantedC4.PostUpdate += e => { activePlanted[e.EntityIndex.Value] = e; RecordState(); };
        demo.EntityEvents.CPlantedC4.Delete += e => { activePlanted.Remove(e.EntityIndex.Value); RecordState(); };

        demo.EntityEvents.CC4.Create += e => { activeCC4[e.EntityIndex.Value] = e; RecordState(); };
        demo.EntityEvents.CC4.PostUpdate += e => { activeCC4[e.EntityIndex.Value] = e; RecordState(); };
        demo.EntityEvents.CC4.Delete += e => { activeCC4.Remove(e.EntityIndex.Value); RecordState(); };

        await using var fs = new FileStream(
            args[0],
            FileMode.Open,
            FileAccess.Read,
            FileShare.ReadWrite | FileShare.Delete);
        try
        {
            var reader = DemoFileReader.Create(demo, fs);
            await reader.ReadAllAsync();
        }
        catch (Exception ex) when (
            ex is EndOfStreamException
            || ex is InvalidDataException
            || string.Equals(ex.GetType().Name, "InvalidProtocolBufferException", StringComparison.Ordinal))
        {
            // Truncated or partially corrupt demo: emit events collected prior to error
        }

        await using var stdout = Console.OpenStandardOutput();
        await using var writer = new Utf8JsonWriter(stdout, new JsonWriterOptions { Indented = false });
        writer.WriteStartObject();
        writer.WriteStartArray("events");
        foreach (var ev in events)
        {
            writer.WriteStartArray();
            writer.WriteNumberValue(ev.Tick);
            writer.WriteStringValue(ev.State);
            writer.WriteNumberValue(ev.X);
            writer.WriteNumberValue(ev.Y);
            writer.WriteNumberValue(ev.Z);
            writer.WriteStringValue(ev.CarrierSid);
            writer.WriteStartArray();
            foreach (var sid in ev.Spotters)
                writer.WriteStringValue(sid);
            writer.WriteEndArray();
            writer.WriteEndArray();
        }
        writer.WriteEndArray();
        writer.WriteEndObject();
        await writer.FlushAsync();
        return 0;
    }
}
