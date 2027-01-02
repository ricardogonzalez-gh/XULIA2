// Reconoce frases de una lista cerrada con Microsoft Speech Platform 11. Proceso aparte porque ese motor solo existe
// en 32 bits. No abre el micrófono: recibe el audio de local_commands.py.
//
//   closed_list.exe <idioma> <archivo UTF-8 con una frase por línea>
//   entrada: 4 bytes (longitud) + audio de 16 kHz, 16 bits, mono, una y otra vez
//   salida:  "listo", y por cada audio "<confianza>\t<frase>" (frase vacía: nada)
using System;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Text;
using Microsoft.Speech.AudioFormat;
using Microsoft.Speech.Recognition;

class ClosedList
{
    static bool Fill(Stream input, byte[] data)
    {
        for (int read = 0; read < data.Length; )
        {
            int count = input.Read(data, read, data.Length - read);
            if (count <= 0) return false;
            read += count;
        }
        return true;
    }

    static int Main(string[] arguments)
    {
        Console.OutputEncoding = new UTF8Encoding(false);
        var culture = new CultureInfo(arguments[0]);
        var phrases = File.ReadAllLines(arguments[1], Encoding.UTF8).Select(l => l.Trim()).Where(l => l.Length > 0).Distinct().ToArray();
        var format = new SpeechAudioFormatInfo(16000, AudioBitsPerSample.Sixteen, AudioChannel.Mono);
        using (var engine = new SpeechRecognitionEngine(culture))
        {
            var builder = new GrammarBuilder(new Choices(phrases));
            builder.Culture = culture;
            engine.LoadGrammar(new Grammar(builder));
            Console.WriteLine("listo");
            var input = Console.OpenStandardInput();
            var length = new byte[4];
            while (Fill(input, length))
            {
                var audio = new byte[BitConverter.ToInt32(length, 0)];
                if (!Fill(input, audio)) break;
                string answer = "0\t";
                try
                {
                    engine.SetInputToAudioStream(new MemoryStream(audio), format);
                    var result = engine.Recognize();
                    if (result != null) answer = result.Confidence.ToString("0.000", CultureInfo.InvariantCulture) + "\t" + result.Text;
                    engine.SetInputToNull();
                }
                catch (Exception problem) { Console.Error.WriteLine(problem.Message); }
                Console.WriteLine(answer);
            }
        }
        return 0;
    }
}
