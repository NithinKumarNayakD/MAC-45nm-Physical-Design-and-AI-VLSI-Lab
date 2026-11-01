module bw_partial_products_8bit (
    input  signed [7:0] a,
    input  signed [7:0] b,
    output reg [15:0] pp0,
    output reg [15:0] pp1,
    output reg [15:0] pp2,
    output reg [15:0] pp3,
    output reg [15:0] pp4,
    output reg [15:0] pp5,
    output reg [15:0] pp6,
    output reg [15:0] pp7
);

    integer i;

    always @(*) begin

        pp0 = 16'b0;
        pp1 = 16'b0;
        pp2 = 16'b0;
        pp3 = 16'b0;
        pp4 = 16'b0;
        pp5 = 16'b0;
        pp6 = 16'b0;
        pp7 = 16'b0;

        /*
         * Positive partial products
         * a[6:0] × b[6:0]
         */

        for (i = 0; i < 7; i = i + 1) begin

            if (a[i] & b[0])
                pp0[i] = 1'b1;

            if (a[i] & b[1])
                pp1[i] = 1'b1;

            if (a[i] & b[2])
                pp2[i] = 1'b1;

            if (a[i] & b[3])
                pp3[i] = 1'b1;

            if (a[i] & b[4])
                pp4[i] = 1'b1;

            if (a[i] & b[5])
                pp5[i] = 1'b1;

            if (a[i] & b[6])
                pp6[i] = 1'b1;

        end

        /*
         * Sign-bit partial products
         * are inverted according to
         * Baugh-Wooley representation.
         */

        for (i = 0; i < 7; i = i + 1) begin

            if (a[7] & b[i])
                pp7[i] = ~1'b0;

        end

    end

endmodule