`timescale 1ns/1ps

module approx_compressor_4to2_tb;

    reg x1, x2, x3, x4, cin;
    wire sum, carry, cout;

    approx_compressor_4to2 uut (
        .x1(x1),
        .x2(x2),
        .x3(x3),
        .x4(x4),
        .cin(cin),
        .sum(sum),
        .carry(carry),
        .cout(cout)
    );

    initial begin

        $monitor("x1=%b x2=%b x3=%b x4=%b cin=%b | sum=%b carry=%b cout=%b",
                 x1, x2, x3, x4, cin, sum, carry, cout);

        x1=0; x2=0; x3=0; x4=0; cin=0;
        #10;

        x1=0; x2=0; x3=0; x4=1; cin=0;
        #10;

        x1=0; x2=1; x3=1; x4=1; cin=0;
        #10;

        x1=1; x2=1; x3=1; x4=1; cin=0;
        #10;

        x1=1; x2=1; x3=1; x4=1; cin=1;
        #10;

        $finish;

    end

endmodule